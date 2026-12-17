"""Unit tests for QuadPod servos, 8-DOF crawl gait, vision greeting, and Gemini voice parsing."""

from __future__ import annotations

import unittest

from src.config import AppConfig, load_config
from src.gait import QuadpodGait
from src.robot import QuadpodCompanion
from src.servos import MockServoController, format_all_servos_frame
from src.vision import FaceObservation, FaceRecognizer, GreetingTracker, pick_primary_face
from src.voice import extract_wake_command, parse_llm_response


class DummySpeech:
    def __init__(self) -> None:
        self.spoken: list[str] = []

    def listen_command(self) -> None:
        return None

    def speak(self, text: str) -> None:
        self.spoken.append(text)


class TestServosAndGait(unittest.TestCase):
    def test_joint_inversion_trim_and_clamping(self) -> None:
        cfg = AppConfig()
        cfg.robot.hardware_backend = "mock"
        cfg.robot.joints["fr_hip"].trim_deg = 3.0
        servos = MockServoController(cfg.robot)

        servos.set_joints({"fr_hip": 110.0, "fl_hip": 200.0})
        # fr_hip is inverted: 180 - 110 + 3 = 73.0
        self.assertAlmostEqual(servos.channel_angles[2], 73.0)
        # fl_hip clamps logical max at 135.0
        self.assertAlmostEqual(servos.angles["fl_hip"], 135.0)

        frame = format_all_servos_frame({0: 90.0, 2: 73.0, 7: 200.0})
        self.assertEqual(frame, "A:90,90,73,90,90,90,90,180\n")

    def test_4_beat_crawl_sequence_has_12_keyframes(self) -> None:
        cfg = AppConfig()
        cfg.robot.hardware_backend = "mock"
        servos = MockServoController(cfg.robot)
        gait = QuadpodGait(servos, cfg.gait)
        seq = gait.build_crawl_sequence(direction=1.0, turn=0.0)
        self.assertEqual(len(seq), 12)  # 4 legs * (lift, sweep, plant)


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

    def test_load_config_yaml(self) -> None:
        cfg = load_config("config.yaml")
        self.assertEqual(len(cfg.robot.joints), 8)
        self.assertEqual(cfg.robot.name, "Buddy")

    def test_face_recognizer_offline_never_crashes(self) -> None:
        cfg = AppConfig()
        cfg.vision.auto_download_models = False
        cfg.vision.models_dir = "nonexistent_models_dir"
        rec = FaceRecognizer(cfg.vision)
        self.assertIn(rec._backend, ("yunet", "dlib", "haar", "none"))


if __name__ == "__main__":
    unittest.main()
