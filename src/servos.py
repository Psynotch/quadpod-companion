"""Servo hardware abstraction for 8-/12-DOF QuadPod (ESP32 Serial/UDP, PCA9685, and Mock)."""

from __future__ import annotations

import logging
import socket
import threading
import time
from abc import ABC, abstractmethod
from typing import Mapping

from src.config import JointConfig, RobotConfig

logger = logging.getLogger(__name__)


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def format_all_servos_frame(
    channel_angles: Mapping[int, float],
    num_channels: int | None = None,
) -> str:
    """Format an ESP32 `A:...\\n` frame, inferring channels when not specified."""
    if num_channels is None:
        # Preserve the legacy 8-channel minimum while automatically supporting
        # the current 12-channel mapping (or any larger configured mapping).
        num_channels = max(8, max(channel_angles, default=7) + 1)
    vals = [f"{int(round(clamp(channel_angles.get(ch, 90.0), 0.0, 180.0)))}" for ch in range(num_channels)]
    return f"A:{','.join(vals)}\n"


class ServoController(ABC):
    """Base servo controller supporting logical angles, trim/inversion, and smoothing."""

    def __init__(self, cfg: RobotConfig) -> None:
        self.cfg = cfg
        self._logical_angles: dict[str, float] = {
            name: j.neutral_deg for name, j in cfg.joints.items()
        }
        self._physical_channels: dict[int, float] = {
            j.channel: self.to_physical_angle(j, j.neutral_deg)
            for j in cfg.joints.values()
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
            self._physical_channels[joint.channel] = physical
            self._write_channel(joint.channel, physical)
        self._flush_frame()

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

    def _flush_frame(self) -> None:
        """Optional hook for frame-batched controllers (ESP32 Serial/UDP)."""

    def send_face_mood(self, mood: str, label: str = "") -> None:
        """Optional hook to update an attached OLED eye display."""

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


class ESP32SerialServoController(ServoController):
    """Drives 8 servos on an ESP32 over USB Serial (`A:a0,...,a7\\n`)."""

    def __init__(self, cfg: RobotConfig) -> None:
        super().__init__(cfg)
        import serial  # type: ignore import-not-found
        import serial.tools.list_ports  # type: ignore import-not-found

        self._lock = threading.Lock()
        self._serial = self._connect_esp32(serial, cfg.esp32_port, cfg.esp32_baud)
        logger.info("Connected to QuadPod ESP32 over Serial (%s).", self._serial.port)
        self.set_joints(self._logical_angles)

    def _connect_esp32(self, serial_mod, port_cfg: str, baud: int):
        if port_cfg and port_cfg.lower() != "auto":
            ser = serial_mod.Serial(port_cfg, baudrate=baud, timeout=0.5)
            time.sleep(1.8)  # Wait for ESP32 auto-reset on port open
            ser.reset_input_buffer()
            return ser

        candidates = list(serial_mod.tools.list_ports.comports())
        for info in candidates:
            desc = f"{info.description} {info.manufacturer or ''}".lower()
            if not any(tag in desc for tag in ("cp210", "ch340", "ch910", "ftdi", "usb", "esp", "uart")):
                continue
            try:
                ser = serial_mod.Serial(info.device, baudrate=baud, timeout=0.4)
                time.sleep(1.8)
                ser.reset_input_buffer()
                ser.write(b"PING\n")
                reply = ser.readline().decode("utf-8", errors="ignore").strip()
                if reply == "PONG":
                    return ser
                ser.close()
            except Exception:
                continue

        raise RuntimeError("No QuadPod ESP32 responded to PING on any USB Serial port.")

    def _write_channel(self, channel: int, physical_deg: float) -> None:
        # Frame sent atomically in _flush_frame
        pass

    def _flush_frame(self) -> None:
        num_ch = max(len(self.cfg.joints), max(self._physical_channels.keys(), default=7) + 1)
        frame = format_all_servos_frame(self._physical_channels, num_channels=num_ch)
        with self._lock:
            self._serial.write(frame.encode("ascii"))

    def send_face_mood(self, mood: str, label: str = "") -> None:
        clean_label = label.replace("\n", " ").replace("\r", " ")[:28]
        cmd = f"FACE:{mood.upper()}:{clean_label}\n" if clean_label else f"FACE:{mood.upper()}\n"
        with self._lock:
            self._serial.write(cmd.encode("ascii"))

    def release_all(self) -> None:
        with self._lock:
            try:
                self._serial.write(b"R\n")
                self._serial.flush()
            finally:
                self._serial.close()
        logger.info("ESP32SerialServoController: released servos and closed port.")


class ESP32UDPServoController(ServoController):
    """Drives 8 servos on an ESP32 wirelessly over Wi-Fi UDP."""

    def __init__(self, cfg: RobotConfig) -> None:
        super().__init__(cfg)
        self._lock = threading.Lock()
        self._addr = (cfg.esp32_udp_host, cfg.esp32_udp_port)
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        logger.info("ESP32UDPServoController targeting %s:%d.", *self._addr)
        self.set_joints(self._logical_angles)

    def _write_channel(self, channel: int, physical_deg: float) -> None:
        pass

    def _flush_frame(self) -> None:
        num_ch = max(len(self.cfg.joints), max(self._physical_channels.keys(), default=7) + 1)
        frame = format_all_servos_frame(self._physical_channels, num_channels=num_ch)
        with self._lock:
            self._sock.sendto(frame.encode("ascii"), self._addr)

    def send_face_mood(self, mood: str, label: str = "") -> None:
        clean_label = label.replace("\n", " ").replace("\r", " ")[:28]
        cmd = f"FACE:{mood.upper()}:{clean_label}\n" if clean_label else f"FACE:{mood.upper()}\n"
        with self._lock:
            self._sock.sendto(cmd.encode("ascii"), self._addr)

    def release_all(self) -> None:
        with self._lock:
            try:
                self._sock.sendto(b"R\n", self._addr)
            finally:
                self._sock.close()
        logger.info("ESP32UDPServoController: sent release packet.")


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
    if backend == "esp32_serial":
        return ESP32SerialServoController(cfg)
    if backend == "esp32_udp":
        return ESP32UDPServoController(cfg)
    if backend == "pca9685":
        return PCA9685ServoController(cfg)

    if backend == "auto":
        for candidate_name, factory in (
            ("ESP32 Serial", ESP32SerialServoController),
            ("PCA9685", PCA9685ServoController),
        ):
            try:
                return factory(cfg)
            except Exception as exc:
                logger.debug("%s unavailable (%s).", candidate_name, exc)
        logger.warning("No ESP32/PCA9685 hardware detected. Falling back to MockServoController.")
        return MockServoController(cfg)

    raise ValueError(f"Unknown hardware_backend: {cfg.hardware_backend!r}")
