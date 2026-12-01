from dataclasses import dataclass
from pathlib import Path
from threading import Condition, Event, Thread
from time import monotonic
from typing import Any

from gestures import Hand


MODEL = Path(__file__).resolve().parent / "assets" / "hand_landmarker.task"
CONNECTIONS = (
    (0, 1), (1, 2), (2, 3), (3, 4), (0, 5), (5, 6), (6, 7), (7, 8),
    (5, 9), (9, 10), (10, 11), (11, 12), (9, 13), (13, 14), (14, 15),
    (15, 16), (13, 17), (17, 18), (18, 19), (19, 20), (17, 0),
)


@dataclass(frozen=True)
class PreviewFrame:
    captured_at: float
    rgb: Any


@dataclass(frozen=True)
class CameraFrame(PreviewFrame):
    landmarks: tuple[tuple[float, float, float], ...]
    hand: Hand | None


@dataclass(frozen=True)
class CameraSnapshot:
    preview: PreviewFrame | None
    tracked: CameraFrame | None
    camera_error: str | None
    tracking_error: str | None


def create_landmarker(mp):
    return mp.tasks.vision.HandLandmarker.create_from_options(
        mp.tasks.vision.HandLandmarkerOptions(
            base_options=mp.tasks.BaseOptions(model_asset_buffer=MODEL.read_bytes()),
            running_mode=mp.tasks.vision.RunningMode.VIDEO,
            num_hands=1,
            min_hand_detection_confidence=0.48,
            min_hand_presence_confidence=0.48,
            min_tracking_confidence=0.47,
        )
    )


def camera_rgb(cv2, np, bgr):
    frame = cv2.flip(bgr, 1)
    if frame.ndim == 2:
        rgb = cv2.cvtColor(frame, cv2.COLOR_GRAY2RGB)
    elif frame.shape[2] == 4:
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGRA2RGB)
    else:
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)

    height, width = rgb.shape[:2]
    center = rgb[height // 10:9 * height // 10:12, width // 10:9 * width // 10:12]
    shadow = float(np.percentile(center.mean(axis=2), 28))
    if shadow < 90:
        gamma = 0.56 + 0.44 * shadow / 90
        values = np.arange(256, dtype=np.float32) / 255
        lut = np.rint(255 * values ** gamma).astype(np.uint8)
        rgb = cv2.LUT(rgb, lut)
    return rgb


def track_frame(mp, landmarker, rgb, captured_at, timestamp_ms):
    image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
    result = landmarker.detect_for_video(image, timestamp_ms)
    landmarks = ()
    hand = None
    if result.hand_landmarks:
        landmarks = tuple((point.x, point.y, point.z) for point in result.hand_landmarks[0])
        height, width = rgb.shape[:2]
        hand = Hand.from_landmarks(landmarks, width / height)
    return CameraFrame(captured_at, rgb, landmarks, hand)


class Camera:
    def __init__(self, index=-1):
        self.index = index
        self.stopping = Event()
        self.frames = Condition()
        self.preview = None
        self.tracked = None
        self.camera_error = None
        self.tracking_error = None
        self.capture_thread = Thread(target=self.capture, name="PalmCadence camera", daemon=True)
        self.tracking_thread = Thread(target=self.track, name="PalmCadence hand tracking", daemon=True)
        self.capture_thread.start()
        self.tracking_thread.start()

    def snapshot(self):
        with self.frames:
            return CameraSnapshot(self.preview, self.tracked, self.camera_error, self.tracking_error)

    def stop(self):
        self.stopping.set()
        with self.frames:
            self.frames.notify_all()

    def running(self):
        return self.capture_thread.is_alive() or self.tracking_thread.is_alive()

    def join(self, timeout):
        end = monotonic() + timeout
        self.capture_thread.join(timeout)
        self.tracking_thread.join(max(0.0, end - monotonic()))

    def open_device(self, cv2):
        indices = (0, 1, 2) if self.index < 0 else (self.index,)
        for index in indices:
            for backend, preferred_size in ((cv2.CAP_DSHOW, (1280, 720)), (cv2.CAP_MSMF, None), (cv2.CAP_DSHOW, None)):
                if self.stopping.is_set():
                    return None, None
                device = cv2.VideoCapture(index, backend)
                if device.isOpened():
                    if preferred_size:
                        device.set(cv2.CAP_PROP_FRAME_WIDTH, preferred_size[0])
                        device.set(cv2.CAP_PROP_FRAME_HEIGHT, preferred_size[1])
                    for _ in range(6):
                        if self.stopping.is_set():
                            break
                        ok, frame = device.read()
                        if ok and frame is not None and frame.size:
                            return device, frame
                        self.stopping.wait(0.055)
                device.release()
        return None, None

    def capture(self):
        device = None
        try:
            import cv2
            import numpy as np

            device, frame = self.open_device(cv2)
            if device is None:
                raise RuntimeError("Windows didn’t return a camera image. Close other camera apps, then select Retry.")
            last_good_frame = monotonic()
            while not self.stopping.is_set():
                if frame is None:
                    ok, frame = device.read()
                    if not ok or frame is None or not frame.size:
                        if monotonic() - last_good_frame > 1.5:
                            raise RuntimeError("The camera stopped sending frames. Select Retry to reconnect.")
                        frame = None
                        self.stopping.wait(0.035)
                        continue
                last_good_frame = monotonic()
                preview = PreviewFrame(last_good_frame, camera_rgb(cv2, np, frame))
                with self.frames:
                    self.preview = preview
                    self.frames.notify()
                frame = None
        except Exception as error:
            if not self.stopping.is_set():
                with self.frames:
                    self.camera_error = str(error) or "The camera could not start."
        finally:
            self.stop()
            if device is not None:
                device.release()

    def track(self):
        try:
            with self.frames:
                self.frames.wait_for(lambda: self.preview is not None or self.stopping.is_set())
            if self.stopping.is_set():
                return

            import cv2
            import mediapipe as mp

            with create_landmarker(mp) as landmarker:
                previous = None
                last_timestamp = -1
                while not self.stopping.is_set():
                    with self.frames:
                        self.frames.wait_for(lambda: self.preview is not previous or self.stopping.is_set())
                        sample = self.preview
                    if self.stopping.is_set():
                        break
                    rgb = sample.rgb
                    height, width = rgb.shape[:2]
                    scale = min(1, 960 / max(width, height))
                    if scale < 1:
                        rgb = cv2.resize(rgb, (round(width * scale), round(height * scale)), interpolation=cv2.INTER_AREA)
                    timestamp = max(int(sample.captured_at * 1000), last_timestamp + 1)
                    tracked = track_frame(mp, landmarker, rgb, sample.captured_at, timestamp)
                    with self.frames:
                        self.tracked = tracked
                    previous = sample
                    last_timestamp = timestamp
        except Exception as error:
            if not self.stopping.is_set():
                with self.frames:
                    self.tracking_error = str(error) or "Hand tracking could not start."
