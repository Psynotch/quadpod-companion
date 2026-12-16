"""Center all 8 SG90 servos to 90 degrees before attaching 3D-printed leg horns."""

from __future__ import annotations

import argparse
from src.config import load_config
from src.servos import create_servo_controller


def main() -> None:
    parser = argparse.ArgumentParser(description="Center all 8 servos at 90 deg for assembly.")
    parser.add_argument("--config", default="config.yaml")
    parser.add_argument("--mock", action="store_true")
    args = parser.parse_args()

    cfg = load_config(args.config)
    if args.mock:
        cfg.robot.hardware_backend = "mock"

    servos = create_servo_controller(cfg.robot)
    neutral_pose = {name: j.neutral_deg for name, j in cfg.robot.joints.items()}
    servos.set_joints(neutral_pose)
    print("All 8 servos commanded to neutral (90 deg). Attach leg horns now!")
    try:
        input("Press ENTER when assembly is complete to release servos...")
    finally:
        servos.release_all()


if __name__ == "__main__":
    main()
