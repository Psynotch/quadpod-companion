"""Face detection & recognition with cooldown greeting tracking."""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

import cv2
import numpy as np

from src.config import VisionConfig

logger = logging.getLogger(__name__)

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".bmp"}


@dataclass(frozen=True)
class FaceObservation:
    """Detected or recognized face in frame pixel coordinates."""

    name: str
    is_known: bool
    confidence: float
    bbox: tuple[int, int, int, int]  # (x1, y1, x2, y2)
    center: tuple[float, float]


class GreetingTracker:
    """Prevents the robot from repeatedly greeting the same person every frame."""

    def __init__(self, cooldown_sec: float = 60.0) -> None:
        self.cooldown_sec = cooldown_sec
        self._last_greeted: dict[str, float] = {}

    def should_greet(self, name: str, now: float | None = None) -> bool:
        if not name or name == "Unknown":
            return False
        now = time.monotonic() if now is None else now
        prev = self._last_greeted.get(name)
        if prev is not None and (now - prev) < self.cooldown_sec:
            return False
        self._last_greeted[name] = now
        return True


class FaceRecognizer:
    """Recognizes enrolled faces via face_recognition, with OpenCV Haar fallback."""

    def __init__(self, cfg: VisionConfig) -> None:
        self.cfg = cfg
        self._known_encodings: list[np.ndarray] = []
        self._known_names: list[str] = []
        self._fr_mod = None
        self._haar = None

        try:
            import face_recognition  # type: ignore import-not-found

            self._fr_mod = face_recognition
            self._load_known_faces(Path(cfg.known_faces_dir))
            logger.info(
                "FaceRecognizer ready using dlib embeddings (%d known faces).",
                len(self._known_names),
            )
        except ImportError:
            cascade_path = cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
            self._haar = cv2.CascadeClassifier(cascade_path)
            logger.warning(
                "face_recognition library not installed; using OpenCV Haar detection only. "
                "Install `face_recognition` on Raspberry Pi to identify people by name."
            )

    def _load_known_faces(self, root: Path) -> None:
        if not root.exists() or self._fr_mod is None:
            return

        for person_dir in sorted(root.iterdir()):
            if not person_dir.is_dir():
                continue
            person_name = person_dir.name
            for img_path in sorted(person_dir.iterdir()):
                if img_path.suffix.lower() not in IMAGE_EXTS:
                    continue
                image = self._fr_mod.load_image_file(str(img_path))
                encodings = self._fr_mod.face_encodings(image)
                if encodings:
                    self._known_encodings.append(encodings[0])
                    self._known_names.append(person_name)
                else:
                    logger.warning("No face found in %s; skipping.", img_path)

    def reload_faces(self) -> None:
        self._known_encodings.clear()
        self._known_names.clear()
        self._load_known_faces(Path(self.cfg.known_faces_dir))

    def detect_faces(self, frame: np.ndarray) -> list[FaceObservation]:
        """Detect and optionally identify faces in a BGR OpenCV frame."""
        if self._fr_mod is not None:
            return self._detect_with_dlib(frame)
        return self._detect_with_haar(frame)

    def _detect_with_dlib(self, frame: np.ndarray) -> list[FaceObservation]:
        assert self._fr_mod is not None
        # Downscale 0.5x for faster inference on Raspberry Pi
        small = cv2.resize(frame, (0, 0), fx=0.5, fy=0.5)
        rgb = cv2.cvtColor(small, cv2.COLOR_BGR2RGB)
        locations = self._fr_mod.face_locations(rgb, model="hog")
        encodings = self._fr_mod.face_encodings(rgb, locations)

        observations: list[FaceObservation] = []
        for (top, right, bottom, left), enc in zip(locations, encodings):
            name = "Unknown"
            is_known = False
            confidence = 0.0

            if self._known_encodings:
                distances = self._fr_mod.face_distance(self._known_encodings, enc)
                best_idx = int(np.argmin(distances))
                best_dist = float(distances[best_idx])
                if best_dist <= self.cfg.match_tolerance:
                    name = self._known_names[best_idx]
                    is_known = True
                    confidence = max(0.0, 1.0 - best_dist)

            x1, y1, x2, y2 = left * 2, top * 2, right * 2, bottom * 2
            observations.append(
                FaceObservation(
                    name=name,
                    is_known=is_known,
                    confidence=confidence,
                    bbox=(x1, y1, x2, y2),
                    center=((x1 + x2) / 2.0, (y1 + y2) / 2.0),
                )
            )

        return observations

    def _detect_with_haar(self, frame: np.ndarray) -> list[FaceObservation]:
        if self._haar is None or self._haar.empty():
            return []
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        rects = self._haar.detectMultiScale(
            gray,
            scaleFactor=1.15,
            minNeighbors=5,
            minSize=(45, 45),
        )
        observations: list[FaceObservation] = []
        for (x, y, w, h) in rects:
            x1, y1, x2, y2 = int(x), int(y), int(x + w), int(y + h)
            observations.append(
                FaceObservation(
                    name="Unknown",
                    is_known=False,
                    confidence=0.6,
                    bbox=(x1, y1, x2, y2),
                    center=(x1 + w / 2.0, y1 + h / 2.0),
                )
            )
        return observations


def pick_primary_face(faces: Sequence[FaceObservation]) -> FaceObservation | None:
    """Prefer known faces, otherwise pick the largest face in frame."""
    if not faces:
        return None
    return max(
        faces,
        key=lambda f: (
            1 if f.is_known else 0,
            (f.bbox[2] - f.bbox[0]) * (f.bbox[3] - f.bbox[1]),
        ),
    )
