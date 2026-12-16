"""Servo hardware abstraction for 8-DOF QuadPod (PCA9685 I2C & Mock backend)."""

from __future__ import annotations

import logging
import time
from abc import ABC, abstractmethod
from typing import Mapping

from src.config import JointConfig, RobotConfig

logger = logging.getLogger(__name__)


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


class ServoController(ABC):
    """Base servo controller supporting logical angles, trim/inversion, and smoothing."""

    def __init__(self, cfg: RobotConfig) -> None:
        self.cfg = cfg
        self._logical_angles: dict[str, float] = {
            name: j.neutral_deg for name, j in cfg.joints.items()
        }

    @property
    def angles(self) -> dict[str, float]:
        """Current logical joint angles in degrees."""
        return dict(self._logical_angles)

    def to_physical_angle(self, joint: JointConfig, logical_deg: float) -> float:
        """Clamp logical angle, apply inversion around 90 deg, and add trim."""
        clamped = clamp(logical_deg, joint.min_deg, joint.max_deg)
        mapped = 180.0 - clamped if joint.invert else clamped
        return clamp(mapped + joint.trim_deg, 0.0, 180.0)

    def set_joints(self, targets: Mapping[str, float]) -> None:
        """Immediately command one or more joints to target logical angles."""
        for name, target in targets.items():
            joint = self.cfg.joints.get(name)
            if joint is None:
                raise KeyError(f"Unknown joint name: {name!r}")
            clamped = clamp(target, joint.min_deg, joint.max_deg)
            self._logical_angles[name] = clamped
            physical = self.to_physical_angle(joint, clamped)
            self._write_channel(joint.channel, physical)

    def move_smooth(
        self,
        targets: Mapping[str, float],
        duration_sec: float = 0.2,
        steps: int = 8,
    ) -> None:
        """Smoothly interpolate current joint angles toward targets."""
        if not targets:
            return

        if steps <= 1 or duration_sec <= 0.0:
            self.set_joints(targets)
            return

        start = {name: self._logical_angles[name] for name in targets}
        dt = duration_sec / steps

        for step in range(1, steps + 1):
            alpha = step / steps
            frame = {
                name: start[name] + (target - start[name]) * alpha
                for name, target in targets.items()
            }
            self.set_joints(frame)
            time.sleep(dt)

    @abstractmethod
    def _write_channel(self, channel: int, physical_deg: float) -> None:
        """Write physical angle (0..180) to hardware or mock driver."""

    @abstractmethod
    def release_all(self) -> None:
        """De-energize all servo channels safely."""


class MockServoController(ServoController):
    """In-memory servo controller for PC development and automated testing."""

    def __init__(self, cfg: RobotConfig) -> None:
        super().__init__(cfg)
        self.channel_angles: dict[int, float] = {}
        self.set_joints(self._logical_angles)

    def _write_channel(self, channel: int, physical_deg: float) -> None:
        self.channel_angles[channel] = physical_deg

    def release_all(self) -> None:
        logger.debug("MockServoController: released all servo channels.")


class PCA9685ServoController(ServoController):
    """16-channel PCA9685 I2C PWM servo driver via adafruit-circuitpython-servokit."""

    def __init__(self, cfg: RobotConfig) -> None:
        super().__init__(cfg)
        from adafruit_servokit import ServoKit  # type: ignore import-not-found

        self._kit = ServoKit(
            channels=cfg.pca9685_channels,
            address=cfg.pca9685_address,
        )
        for joint in cfg.joints.values():
            self._kit.servo[joint.channel].set_pulse_width_range(
                cfg.servo_min_pulse_us,
                cfg.servo_max_pulse_us,
            )
        self.set_joints(self._logical_angles)

    def _write_channel(self, channel: int, physical_deg: float) -> None:
        self._kit.servo[channel].angle = physical_deg

    def release_all(self) -> None:
        for joint in self.cfg.joints.values():
            self._kit.servo[joint.channel].angle = None
        logger.info("PCA9685ServoController: released all servo channels.")


def create_servo_controller(cfg: RobotConfig) -> ServoController:
    """Create the configured servo controller with optional auto-detection."""
    backend = cfg.hardware_backend.lower().strip()
    if backend == "mock":
        logger.info("Using MockServoController.")
        return MockServoController(cfg)

    if backend == "pca9685":
        return PCA9685ServoController(cfg)

    if backend == "auto":
        try:
            return PCA9685ServoController(cfg)
        except Exception as exc:
            logger.warning(
                "PCA9685 hardware unavailable (%s). Falling back to MockServoController.",
                exc,
            )
            return MockServoController(cfg)

    raise ValueError(f"Unknown hardware_backend: {cfg.hardware_backend!r}")
