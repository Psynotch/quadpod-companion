"""Main coordinator linking vision, voice, and 8-/12-DOF robot motion."""

from __future__ import annotations

import logging
import queue
import threading
import time
from typing import Callable

import cv2

from src.config import AppConfig
from src.gait import QuadpodGait
from src.kinematics_12dof import Spider12DOFGait, SpiderGeometry
from src.servos import ServoController, create_servo_controller
from src.vision import FaceObservation, FaceRecognizer, GreetingTracker, pick_primary_face
from src.voice import SpeechIO, create_brain

logger = logging.getLogger(__name__)


class QuadpodCompanion:
    """Thread-safe coordinator for Buddy's body, eyes, and voice."""

    def __init__(
        self,
        config: AppConfig,
        servos: ServoController | None = None,
        recognizer: FaceRecognizer | None = None,
        speech: SpeechIO | None = None,
        text_mode: bool = False,
    ) -> None:
        self.cfg = config
        # All gait/body movements share this lock. Face tracking must never
        # write servo targets while a queued action is running.
        self._motion_lock = threading.RLock()
        self._speech_lock = threading.Lock()
        self.servos = servos or create_servo_controller(config.robot)
        if config.robot.dof == 12:
            geom = SpiderGeometry(
                length_a=config.gait.length_a,
                length_b=config.gait.length_b,
                length_c=config.gait.length_c,
                x_default=config.gait.x_default,
                y_default=config.gait.y_default,
                z_default=config.gait.z_default,
                z_up=config.gait.z_up,
                z_sit=config.gait.z_sit,
                y_step=config.gait.y_step,
            )
            self.gait: Spider12DOFGait | QuadpodGait = Spider12DOFGait(
                self.servos, config.gait, geom=geom
            )
        else:
            self.gait = QuadpodGait(self.servos, config.gait)
        self.recognizer = recognizer if recognizer is not None else (
            FaceRecognizer(config.vision) if config.vision.enabled else None
        )
        self.greeter = GreetingTracker(config.vision.greet_cooldown_sec)
        self.brain = create_brain(config.robot, config.voice)
        self.speech = speech or SpeechIO(config.voice, force_text=text_mode)

        self._action_queue: queue.Queue[str] = queue.Queue()
        self._stop_event = threading.Event()
        self._state_lock = threading.Lock()
        self._visible_person: str | None = None
        self._current_action: str = "stand"

        self._action_map: dict[str, Callable[[], None]] = {
            "stand": self.gait.stand,
            "sit": self.gait.sit,
            "walk_forward": lambda: self.gait.walk_forward(cycles=2),
            "walk_backward": lambda: self.gait.walk_backward(cycles=2),
            "turn_left": lambda: self.gait.turn_left(cycles=2),
            "turn_right": lambda: self.gait.turn_right(cycles=2),
            "wave": self.gait.wave_hello,
            "shake": self.gait.hand_shake,
            "wiggle": self.gait.happy_wiggle,
            "dance": self.gait.body_dance,
        }

    @property
    def visible_person(self) -> str | None:
        with self._state_lock:
            return self._visible_person

    def enqueue_action(self, action: str) -> None:
        if action and action != "none" and action in self._action_map:
            self._action_queue.put(action)

    def execute_action(self, action: str) -> bool:
        handler = self._action_map.get(action)
        if handler is None:
            return False
        # Keep each gait/gesture atomic with respect to face-follow movement.
        with self._motion_lock:
            with self._state_lock:
                self._current_action = action
            handler()
        return True

    def _speak(self, text: str) -> None:
        """Serialize all speech output from the vision and voice threads."""
        with self._speech_lock:
            self.speech.speak(text)

    def handle_user_utterance(self, text: str) -> str:
        """Process one user command/question, speak reply, and queue body action."""
        person = self.visible_person
        resp = self.brain.respond(text, visible_person=person)
        self.servos.send_face_mood("SPEAK")
        try:
            self._speak(resp.reply)
        finally:
            self.servos.send_face_mood("IDLE")
        self.enqueue_action(resp.action)
        return resp.action

    def process_faces(
        self,
        faces: list[FaceObservation],
        frame_width: int,
        now: float | None = None,
    ) -> FaceObservation | None:
        """Update visible person, trigger friendly greeting, and track face with yaw."""
        primary = pick_primary_face(faces)
        with self._state_lock:
            self._visible_person = primary.name if primary else None

        if primary is None:
            return None

        if primary.is_known and self.greeter.should_greet(primary.name, now=now):
            self.servos.send_face_mood("HAPPY", f"Hi {primary.name}!")
            self._speak(f"Hey {primary.name}! So good to see you!")
            self.enqueue_action("wave")
        elif self.cfg.vision.track_face_idle and not self._stop_event.is_set():
            # Tracking is deliberately best-effort: skip this frame rather than
            # competing with an active or queued gait/gesture.
            if self._motion_lock.acquire(blocking=False):
                try:
                    if self._action_queue.empty() and not self._stop_event.is_set():
                        err_x = primary.center[0] - (frame_width / 2.0)
                        if abs(err_x) > self.cfg.vision.face_deadband_px:
                            delta = max(-4.0, min(4.0, err_x * self.cfg.vision.yaw_track_gain))
                            self.gait.look_yaw(delta, duration_sec=0.06)
                finally:
                    self._motion_lock.release()

        return primary

    def _motion_worker(self) -> None:
        with self._motion_lock:
            self.gait.stand()
        while not self._stop_event.is_set():
            try:
                action = self._action_queue.get(timeout=0.2)
            except queue.Empty:
                continue
            # A queued command should not start after shutdown has begun.
            if self._stop_event.is_set():
                self._action_queue.task_done()
                break
            try:
                self.execute_action(action)
            except Exception as exc:
                logger.exception("Motion action %r failed: %s", action, exc)
            finally:
                self._action_queue.task_done()

    def _voice_worker(self) -> None:
        while not self._stop_event.is_set():
            self.servos.send_face_mood("LISTEN")
            text = self.speech.listen_command()
            if text is None:
                continue
            if text.lower() in ("quit", "exit", "bye", "shutdown"):
                self.servos.send_face_mood("SLEEP")
                self._speak("Goodbye! Resting my legs now.")
                self._stop_event.set()
                break
            self.handle_user_utterance(text)

    def run(self, headless: bool = False) -> None:
        """Start motion, voice, and vision loops until stopped."""
        motion_thread = threading.Thread(target=self._motion_worker, daemon=True)
        motion_thread.start()

        voice_thread = None
        if self.cfg.voice.enabled:
            voice_thread = threading.Thread(target=self._voice_worker, daemon=True)
            voice_thread.start()

        cap = None
        try:
            if self.cfg.vision.enabled and self.recognizer is not None:
                cap = cv2.VideoCapture(self.cfg.vision.camera_source)
                if not cap.isOpened():
                    raise RuntimeError(
                        f"Could not open camera {self.cfg.vision.camera_source!r}"
                    )
                cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.cfg.vision.width)
                cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.cfg.vision.height)

                while not self._stop_event.is_set():
                    ok, frame = cap.read()
                    if not ok:
                        time.sleep(0.05)
                        continue
                    if self.cfg.vision.flip_horizontal:
                        frame = cv2.flip(frame, 1)
                    if self.cfg.vision.flip_vertical:
                        frame = cv2.flip(frame, 0)

                    faces = self.recognizer.detect_faces(frame)
                    primary = self.process_faces(faces, frame_width=frame.shape[1])

                    if not headless:
                        for f in faces:
                            x1, y1, x2, y2 = f.bbox
                            color = (0, 255, 0) if f.is_known else (0, 200, 255)
                            cv2.rectangle(frame, (x1, y1), (x2, y2), color, 2)
                            label = f"{f.name} ({f.confidence:.2f})" if f.is_known else f.name
                            cv2.putText(
                                frame,
                                label,
                                (x1, max(20, y1 - 8)),
                                cv2.FONT_HERSHEY_SIMPLEX,
                                0.6,
                                color,
                                2,
                            )
                        status = f"Buddy | Seeing: {primary.name if primary else 'Nobody'}"
                        cv2.putText(
                            frame,
                            status,
                            (10, 25),
                            cv2.FONT_HERSHEY_SIMPLEX,
                            0.65,
                            (255, 255, 255),
                            2,
                        )
                        cv2.imshow("QuadPod Companion", frame)
                        if (cv2.waitKey(1) & 0xFF) == ord("q"):
                            self._stop_event.set()
                            break
            else:
                while not self._stop_event.is_set():
                    time.sleep(0.2)
        except KeyboardInterrupt:
            self._stop_event.set()
        finally:
            self._stop_event.set()
            if cap is not None:
                cap.release()
            if not headless:
                try:
                    cv2.destroyAllWindows()
                except Exception:
                    pass
            # Do not issue the shutdown pose while a walk/gesture is still
            # writing servo targets. Actions are finite, so wait for the worker
            # to finish before sitting and releasing the hardware.
            motion_thread.join()
            with self._motion_lock:
                try:
                    self.gait.sit(duration_sec=0.3)
                except Exception:
                    logger.exception("Could not move Buddy into the shutdown sit pose.")
                finally:
                    self.servos.release_all()
            if voice_thread is not None:
                voice_thread.join(timeout=0.5)
            logger.info("QuadPod Companion shut down cleanly.")
