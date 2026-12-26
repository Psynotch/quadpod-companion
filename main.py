"""CLI entry point for the configurable 8-/12-DOF AI QuadPod Companion Robot."""

from __future__ import annotations

import argparse
import logging

from src.config import load_config
from src.robot import QuadpodCompanion


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Buddy: 12-DOF ESP32 QuadPod Robot with Face Recognition & Gemini Voice (also supports 8-DOF)."
    )
    parser.add_argument("--config", default="config.yaml", help="Path to config.yaml")
    parser.add_argument("--mock", action="store_true", help="Force MockServoController")
    parser.add_argument("--port", default=None, help="ESP32 Serial port (e.g. COM3 or /dev/ttyUSB0)")
    parser.add_argument("--udp", default=None, help="ESP32 Wi-Fi UDP IP address (e.g. 192.168.1.50)")
    parser.add_argument("--camera", default=None, help="Camera index (0) or ESP32-CAM stream URL")
    parser.add_argument("--text", action="store_true", help="Use keyboard chat instead of mic")
    parser.add_argument("--headless", action="store_true", help="Disable OpenCV GUI window")
    parser.add_argument("--no-vision", action="store_true", help="Disable camera/face loop")
    parser.add_argument("--no-voice", action="store_true", help="Disable voice/chat loop")
    parser.add_argument("--verbose", action="store_true", help="Enable debug logging")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    cfg = load_config(args.config)
    if args.mock:
        cfg.robot.hardware_backend = "mock"
    elif args.udp:
        cfg.robot.hardware_backend = "esp32_udp"
        cfg.robot.esp32_udp_host = args.udp
    elif args.port:
        cfg.robot.hardware_backend = "esp32_serial"
        cfg.robot.esp32_port = args.port
    if args.camera is not None:
        cfg.vision.camera_source = int(args.camera) if args.camera.isdigit() else args.camera
    if args.no_vision:
        cfg.vision.enabled = False
    if args.no_voice:
        cfg.voice.enabled = False

    bot = QuadpodCompanion(cfg, text_mode=args.text)
    bot.run(headless=args.headless)


if __name__ == "__main__":
    main()
