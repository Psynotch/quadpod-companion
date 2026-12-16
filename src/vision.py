"""Face detection & recognition (OpenCV YuNet/SFace, dlib, or Haar) with cooldown tracking."""

from __future__ import annotations

import logging
import time
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

import cv2
import numpy as np

from src.config import VisionConfig

logger = logging.getLogger(__name__)

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".bmp"}

YUNET_FILENAME = "face_detection_yunet_2023mar.onnx"
SFACE_FILENAME = "face_recognition_sface_2021dec.onnx"
YUNET_URL = f"https://huggingface.co/opencv/face_detection_yunet/resolve/main/{YUNET_FILENAME}"
SFACE_URL = f"https://huggingface.co/opencv/face_recognition_sface/resolve/main/{SFACE_FILENAME}"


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


def _ensure_model_file(path: Path, url: str, min_bytes: int = 50_000) -> bool:
    """Ensure ONNX model exists locally, downloading it atomically if needed."""
    if path.exists() and path.stat().st_size >= min_bytes:
        return True

    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(".onnx.tmp")
    try:
        logger.info("Downloading %s...", path.name)
        with urllib.request.urlopen(url, timeout=20) as resp, tmp_path.open("wb") as out:
            out.write(resp.read())
        if tmp_path.stat().st_size < min_bytes:
            tmp_path.unlink(missing_ok=True)
            return False
        tmp_path.replace(path)
        logger.info("Saved %s (%d KB).", path.name, path.stat().st_size // 1024)
        return True
    except Exception as exc:
        logger.warning("Could not download %s (%s).", path.name, exc)
        tmp_path.unlink(missing_ok=True)
        return False


def _has_enrolled_images(faces_dir: Path) -> bool:
    if not faces_dir.exists():
        return False
    for person_dir in faces_dir.iterdir():
        if not person_dir.is_dir():
            continue
        for img_path in person_dir.iterdir():
            if img_path.suffix.lower() in IMAGE_EXTS:
                return True
    return False


class FaceRecognizer:
    """Multi-backend face detector & recognizer compatible with OpenCV 4.x and 5.0."""

    def __init__(self, cfg: VisionConfig) -> None:
        self.cfg = cfg
        self._backend = "none"
        self._known_encodings: list[np.ndarray] = []
        self._known_names: list[str] = []

        self._yunet = None
        self._sface = None
        self._fr_mod = None
        self._haar = None

        if self._init_yunet_sface():
            return
        if self._init_dlib():
            return
        if self._init_haar():
            return

        logger.warning(
            "No face detector backend available in this OpenCV build. "
            "Vision face detection is inactive; voice and servo controls still work."
        )

    def _init_yunet_sface(self) -> bool:
        face_det_cls = getattr(cv2, "FaceDetectorYN", None)
        if face_det_cls is None:
            return False

        models_dir = Path(self.cfg.models_dir)
        yunet_path = models_dir / YUNET_FILENAME
        if not yunet_path.exists():
            if not self.cfg.auto_download_models:
                return False
            if not _ensure_model_file(yunet_path, YUNET_URL):
                return False

        try:
            self._yunet = face_det_cls.create(
                str(yunet_path),
                "",
                (320, 320),
                0.85,
                0.3,
                5000,
            )
        except Exception as exc:
            logger.warning("Failed to initialize OpenCV YuNet detector: %s", exc)
            self._yunet = None
            return False

        self._backend = "yunet"
        faces_dir = Path(self.cfg.known_faces_dir)
        face_rec_cls = getattr(cv2, "FaceRecognizerSF", None)

        if face_rec_cls is not None and _has_enrolled_images(faces_dir):
            sface_path = models_dir / SFACE_FILENAME
            ready = sface_path.exists() or (
                self.cfg.auto_download_models and _ensure_model_file(sface_path, SFACE_URL)
            )
            if ready:
                try:
                    self._sface = face_rec_cls.create(str(sface_path), "")
                    self._load_sface_known_faces(faces_dir)
                    logger.info(
                        "FaceRecognizer ready using OpenCV YuNet + SFace (%d enrolled embeddings).",
                        len(self._known_names),
                    )
                    return True
                except Exception as exc:
                    logger.warning("Failed to initialize OpenCV SFace recognizer: %s", exc)
                    self._sface = None

        logger.info("FaceRecognizer ready using OpenCV YuNet face detection.")
        return True

    def _init_dlib(self) -> bool:
        try:
            import face_recognition  # type: ignore import-not-found

            self._fr_mod = face_recognition
            self._backend = "dlib"
            self._load_dlib_known_faces(Path(self.cfg.known_faces_dir))
            logger.info(
                "FaceRecognizer ready using dlib embeddings (%d known faces).",
                len(self._known_names),
            )
            return True
        except ImportError:
            return False

    def _init_haar(self) -> bool:
        cascade_cls = getattr(cv2, "CascadeClassifier", None)
        if cascade_cls is None:
            xobj = getattr(cv2, "xobjdetect", None)
            cascade_cls = getattr(xobj, "CascadeClassifier", None) if xobj is not None else None

        data_mod = getattr(cv2, "data", None)
        haar_dir = getattr(data_mod, "haarcascades", None) if data_mod is not None else None
        if cascade_cls is None or not haar_dir:
            return False

        cascade_path = Path(haar_dir) / "haarcascade_frontalface_default.xml"
        if not cascade_path.exists():
            return False

        clf = cascade_cls(str(cascade_path))
        if clf.empty():
            return False

        self._haar = clf
        self._backend = "haar"
        logger.info("FaceRecognizer ready using OpenCV Haar detection (no named ID).")
        return True

    def _load_sface_known_faces(self, root: Path) -> None:
        if not root.exists() or self._yunet is None or self._sface is None:
            return
        for person_dir in sorted(root.iterdir()):
            if not person_dir.is_dir():
                continue
            person_name = person_dir.name
            for img_path in sorted(person_dir.iterdir()):
                if img_path.suffix.lower() not in IMAGE_EXTS:
                    continue
                img = cv2.imread(str(img_path))
                if img is None:
                    continue
                h, w = img.shape[:2]
                self._yunet.setInputSize((w, h))
                _, faces = self._yunet.detect(img)
                if faces is not None and len(faces) > 0:
                    aligned = self._sface.alignCrop(img, faces[0])
                    feat = self._sface.feature(aligned)
                    self._known_encodings.append(feat)
                    self._known_names.append(person_name)
                else:
                    logger.warning("No face found in %s; skipping.", img_path)

    def _load_dlib_known_faces(self, root: Path) -> None:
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
        faces_dir = Path(self.cfg.known_faces_dir)
        if self._backend == "yunet" and self._sface is not None:
            self._load_sface_known_faces(faces_dir)
        elif self._backend == "dlib":
            self._load_dlib_known_faces(faces_dir)

    def detect_faces(self, frame: np.ndarray) -> list[FaceObservation]:
        """Detect and optionally identify faces in a BGR OpenCV frame."""
        if frame is None or frame.size == 0:
            return []
        if self._backend == "yunet":
            return self._detect_with_yunet(frame)
        if self._backend == "dlib":
            return self._detect_with_dlib(frame)
        if self._backend == "haar":
            return self._detect_with_haar(frame)
        return []

    def _detect_with_yunet(self, frame: np.ndarray) -> list[FaceObservation]:
        assert self._yunet is not None
        h, w = frame.shape[:2]
        self._yunet.setInputSize((w, h))
        _, faces = self._yunet.detect(frame)
        if faces is None or len(faces) == 0:
            return []

        fr_cosine = getattr(
            cv2,
            "FaceRecognizerSF_FR_COSINE",
            getattr(getattr(cv2, "FaceRecognizerSF", object), "FR_COSINE", 0),
        )

        observations: list[FaceObservation] = []
        for face in faces:
            x, y, bw, bh = int(face[0]), int(face[1]), int(face[2]), int(face[3])
            x1, y1 = max(0, x), max(0, y)
            x2, y2 = min(w, x + bw), min(h, y + bh)
            det_conf = float(face[-1])

            name = "Unknown"
            is_known = False
            confidence = det_conf

            if self._sface is not None and self._known_encodings:
                aligned = self._sface.alignCrop(frame, face)
                feat = self._sface.feature(aligned)
                best_score = -1.0
                best_name = "Unknown"
                for k_name, k_feat in zip(self._known_names, self._known_encodings):
                    score = float(self._sface.match(k_feat, feat, fr_cosine))
                    if score > best_score:
                        best_score = score
                        best_name = k_name
                if best_score >= self.cfg.sface_cosine_threshold:
                    name = best_name
                    is_known = True
                    confidence = max(0.0, min(1.0, best_score))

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

    def _detect_with_dlib(self, frame: np.ndarray) -> list[FaceObservation]:
        assert self._fr_mod is not None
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
