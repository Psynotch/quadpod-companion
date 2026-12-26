"""Unit tests for QuadPod servos, 8-DOF crawl gait, vision greeting, and Gemini voice parsing."""

from __future__ import annotations

import threading
import unittest

from src.config import AppConfig, default_joints_for_dof, load_config
from src.gait import QuadpodGait
from src.kinematics_12dof import Spider12DOFGait, cartesian_to_polar, polar_to_servo
from src.robot import QuadpodCompanion
from src.servos import MockServoController, format_all_servos_frame
from src.vision import FaceObservation, FaceRecognizer, GreetingTracker, pick_primary_face
from src.voice import FallbackBrain, extract_wake_command, parse_llm_response


class DummySpeech:
    def __init__(self) -> None:
        self.spoken: list[str] = []

    def listen_command(self) -> None:
        return None

    def speak(self, text: str) -> None:
        self.spoken.append(text)


class TestServosAndGait(unittest.TestCase):
    def test_joint_inversion_trim_and_clamping_8dof(self) -> None:
        cfg = AppConfig()
        cfg.robot.dof = 8
        cfg.robot.hardware_backend = "mock"
        cfg.robot.joints = default_joints_for_dof(8)
        cfg.robot.joints["fr_hip"].trim_deg = 3.0
        servos = MockServoController(cfg.robot)

        servos.set_joints({"fr_hip": 110.0, "fl_hip": 200.0})
        # fr_hip is inverted: 180 - 110 + 3 = 73.0
        self.assertAlmostEqual(servos.channel_angles[2], 73.0)
        # fl_hip clamps logical max at 135.0
        self.assertAlmostEqual(servos.angles["fl_hip"], 135.0)

        frame = format_all_servos_frame({0: 90.0, 2: 73.0, 7: 200.0}, num_channels=8)
        self.assertEqual(frame, "A:90,90,73,90,90,90,90,180\n")

        # Infer both supported robot layouts without forcing callers to pass a count.
        neutral_8 = format_all_servos_frame({i: 90.0 for i in range(8)})
        self.assertEqual(neutral_8, "A:90,90,90,90,90,90,90,90\n")
        neutral_12 = format_all_servos_frame({i: 90.0 for i in range(12)})
        self.assertEqual(neutral_12, "A:90,90,90,90,90,90,90,90,90,90,90,90\n")

    def test_4_beat_crawl_sequence_has_12_keyframes(self) -> None:
        cfg = AppConfig()
        cfg.robot.dof = 8
        cfg.robot.hardware_backend = "mock"
        cfg.robot.joints = default_joints_for_dof(8)
        servos = MockServoController(cfg.robot)
        gait = QuadpodGait(servos, cfg.gait)
        seq = gait.build_crawl_sequence(direction=1.0, turn=0.0)
        self.assertEqual(len(seq), 12)  # 4 legs * (lift, sweep, plant)

    def test_12dof_regis_ik_neutral_and_crawl(self) -> None:
        # At (x=82.5, y=0, z=-77.5) with default geometry, all legs map to 90 deg
        alpha, beta, gamma = cartesian_to_polar(82.5, 0.0, -77.5)
        self.assertAlmostEqual(alpha, 0.0, places=3)
        self.assertAlmostEqual(beta, 90.0, places=3)
        self.assertAlmostEqual(gamma, 0.0, places=3)
        for leg in ("fr", "rr", "fl", "rl"):
            f, t, c = polar_to_servo(leg, alpha, beta, gamma)
            self.assertAlmostEqual(f, 90.0, places=3)
            self.assertAlmostEqual(t, 90.0, places=3)
            self.assertAlmostEqual(c, 90.0, places=3)

        cfg = AppConfig()
        cfg.robot.hardware_backend = "mock"
        servos = MockServoController(cfg.robot)
        gait = Spider12DOFGait(servos, cfg.gait)
        frames = gait.build_crawl_sites(direction=1.0, turn=0.0)
        self.assertEqual(len(frames), 12)
        frame12 = format_all_servos_frame({i: 90.0 for i in range(12)}, num_channels=12)
        self.assertEqual(frame12, "A:90,90,90,90,90,90,90,90,90,90,90,90\n")


class TestVoiceAndParsing(unittest.TestCase):
    def test_wake_word_stripping(self) -> None:
        self.assertIsNone(extract_wake_command("what time is it", ["buddy"], True))
        self.assertEqual(
            extract_wake_command("Hey Buddy, walk forward", ["buddy", "hey buddy"], True),
            "walk forward",
        )

    def test_parse_json_with_fences_and_fallback(self) -> None:
        raw = '```json\n{"reply": "Hi friend!", "action": "wave"}\n```'
        parsed = parse_llm_response(raw)
        self.assertEqual(parsed.reply, "Hi friend!")
        self.assertEqual(parsed.action, "wave")

        invalid = parse_llm_response('{"reply": "Oops", "action": "fly_to_moon"}')
        self.assertEqual(invalid.action, "none")

        brain = FallbackBrain("Buddy")
        self.assertEqual(brain.respond("shake my hand").action, "shake")
        self.assertEqual(brain.respond("do a dance").action, "dance")


class TestVisionAndCoordinator(unittest.TestCase):
    def test_greeting_cooldown_and_face_tracking(self) -> None:
        tracker = GreetingTracker(cooldown_sec=60.0)
        self.assertTrue(tracker.should_greet("Owais", now=100.0))
        self.assertFalse(tracker.should_greet("Owais", now=120.0))
        self.assertTrue(tracker.should_greet("Owais", now=165.0))
        self.assertFalse(tracker.should_greet("Unknown", now=200.0))

    def test_companion_greets_known_face_and_queues_wave(self) -> None:
        cfg = AppConfig()
        cfg.robot.hardware_backend = "mock"
        cfg.vision.enabled = False
        servos = MockServoController(cfg.robot)
        speech = DummySpeech()
        bot = QuadpodCompanion(cfg, servos=servos, speech=speech, text_mode=True)

        face = FaceObservation("Owais", True, 0.92, (200, 100, 320, 220), (260.0, 160.0))
        chosen = pick_primary_face([face])
        self.assertEqual(chosen, face)

        bot.process_faces([face], frame_width=640, now=50.0)
        self.assertEqual(len(speech.spoken), 1)
        self.assertIn("Owais", speech.spoken[0])
        self.assertEqual(bot._action_queue.get_nowait(), "wave")

    def test_face_tracking_skips_during_motion_action(self) -> None:
        cfg = AppConfig()
        cfg.robot.hardware_backend = "mock"
        cfg.vision.enabled = False
        cfg.vision.track_face_idle = True
        bot = QuadpodCompanion(
            cfg,
            servos=MockServoController(cfg.robot),
            speech=DummySpeech(),
            text_mode=True,
        )

        action_started = threading.Event()
        finish_action = threading.Event()
        tracking_calls: list[float] = []

        def blocking_wave() -> None:
            action_started.set()
            finish_action.wait(timeout=2.0)

        bot.gait.wave_hello = blocking_wave
        bot.gait.look_yaw = lambda delta, duration_sec=0.08: tracking_calls.append(delta)

        worker = threading.Thread(target=lambda: bot.execute_action("wave"))
        worker.start()
        self.assertTrue(action_started.wait(timeout=1.0))

        unknown_face = FaceObservation(
            "Unknown", False, 0.7, (450, 100, 570, 220), (510.0, 160.0)
        )
        bot.process_faces([unknown_face], frame_width=640, now=51.0)

        self.assertEqual(
            tracking_calls,
            [],
            "Face tracking must not issue servo movement during an active gesture.",
        )
        finish_action.set()
        worker.join(timeout=1.0)
        self.assertFalse(worker.is_alive())

    def test_load_config_yaml(self) -> None:
        cfg = load_config("config.yaml")
        self.assertEqual(cfg.robot.dof, 12)
        self.assertEqual(len(cfg.robot.joints), 12)
        self.assertEqual(cfg.robot.name, "Buddy")

    def test_face_recognizer_offline_never_crashes(self) -> None:
        cfg = AppConfig()
        cfg.vision.auto_download_models = False
        cfg.vision.models_dir = "nonexistent_models_dir"
        rec = FaceRecognizer(cfg.vision)
        self.assertIn(rec._backend, ("yunet", "dlib", "haar", "none"))


if __name__ == "__main__":
    unittest.main()
