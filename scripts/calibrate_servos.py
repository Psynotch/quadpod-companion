"""Center all 12 (or 8) servos to 90 degrees before attaching 3D-printed leg horns."""

from __future__ import annotations

import argparse
from src.config import load_config
from src.servos import create_servo_controller


def main() -> None:
    parser = argparse.ArgumentParser(description="Center all 8 servos at 90 deg for assembly.")
    parser.add_argument("--config", default="config.yaml")
    parser.add_argument("--mock", action="store_true")
    parser.add_argument("--port", default=None, help="ESP32 Serial port (e.g. COM3)")
    parser.add_argument("--udp", default=None, help="ESP32 Wi-Fi UDP IP address")
    args = parser.parse_args()

    cfg = load_config(args.config)
    if args.mock:
        cfg.robot.hardware_backend = "mock"
    elif args.udp:
        cfg.robot.hardware_backend = "esp32_udp"
        cfg.robot.esp32_udp_host = args.udp
    elif args.port:
        cfg.robot.hardware_backend = "esp32_serial"
        cfg.robot.esp32_port = args.port

    servos = create_servo_controller(cfg.robot)
    neutral_pose = {name: j.neutral_deg for name, j in cfg.robot.joints.items()}
    servos.set_joints(neutral_pose)
    print(f"All {len(neutral_pose)} servos commanded to neutral (90 deg). Attach leg horns now!")
    try:
        input("Press ENTER when assembly is complete to release servos...")
    finally:
        servos.release_all()


if __name__ == "__main__":
    main()
