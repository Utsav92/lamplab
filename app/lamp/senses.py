"""What the webcam says about the person: there or not, where, how close, mood, a waving hand. Frames are not stored."""
import pathlib, threading, time
import numpy as np

MODELS = pathlib.Path(__file__).resolve().parents[2] / "models"


class Senses:
    def __init__(self):
        self.lock = threading.Lock()
        self.face = self.hand = None
        self.error = None
        self.wave = []
        self.closed_since = None

    def _load(self):
        import mediapipe as mp
        from mediapipe.tasks.python import BaseOptions, vision
        self.mp = mp
        self.face = vision.FaceLandmarker.create_from_options(vision.FaceLandmarkerOptions(
            base_options=BaseOptions(model_asset_path=str(MODELS / "face_landmarker.task")), num_faces=1,
            output_face_blendshapes=True))
        self.hand = vision.HandLandmarker.create_from_options(vision.HandLandmarkerOptions(
            base_options=BaseOptions(model_asset_path=str(MODELS / "hand_landmarker.task")), num_hands=1))

    def read(self, jpeg):
        """-> {face: bool, x, size, mood, scores, eyes_tired, waving}"""
        import cv2
        with self.lock:
            if self.error:
                return {"error": self.error}
            try:
                if self.face is None:
                    self._load()
            except Exception as e:
                self.error = "camera models unavailable: %s" % e
                return {"error": self.error}
            img = cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR)
            if img is None:
                return {"error": "not an image"}
            frame = self.mp.Image(image_format=self.mp.ImageFormat.SRGB, data=cv2.cvtColor(img, cv2.COLOR_BGR2RGB))
            f, h = self.face.detect(frame), self.hand.detect(frame)
            out = {"face": False, "waving": self._waving(h), "eyes_tired": False}
            if f.face_landmarks:
                xs = [p.x for p in f.face_landmarks[0]]
                out.update(face=True, x=float(np.mean(xs)), size=float(max(xs) - min(xs)))
                b = {c.category_name: c.score for c in f.face_blendshapes[0]}
                out.update(mood_of(b))
                closed = (b.get("eyeBlinkLeft", 0) + b.get("eyeBlinkRight", 0)) / 2 > 0.55
                self.closed_since = (self.closed_since or time.time()) if closed else None
                out["eyes_tired"] = bool(self.closed_since and time.time() - self.closed_since > 1.5)
            return out

    def _waving(self, h):
        now = time.time()
        if h.hand_landmarks:
            self.wave.append((now, h.hand_landmarks[0][9].x))
        self.wave = [p for p in self.wave if now - p[0] < 2.0]
        if len(self.wave) < 4:
            return False
        x = [p[1] for p in self.wave]
        turns, direction = 0, 0
        for a, b in zip(x, x[1:]):
            if abs(b - a) > 0.035:
                d = 1 if b > a else -1
                turns += int(direction != 0 and d != direction)
                direction = d
        if turns >= 2:
            self.wave = []
            return True
        return False


def mood_of(b):
    g = lambda *k: sum(b.get(n, 0.0) for n in k) / len(k)
    scores = {"happy": g("mouthSmileLeft", "mouthSmileRight"),
              "surprised": (g("jawOpen") + g("browInnerUp") + g("eyeWideLeft", "eyeWideRight")) / 2.2,
              "sad": max(g("mouthFrownLeft", "mouthFrownRight") * 2.0, g("browInnerUp") * g("mouthShrugLower") * 2),
              "frustrated": g("browDownLeft", "browDownRight") * 0.9}
    mood = max(scores, key=scores.get)
    return {"mood": mood if scores[mood] > 0.4 else "neutral", "scores": {k: round(float(v), 2) for k, v in scores.items()}}
