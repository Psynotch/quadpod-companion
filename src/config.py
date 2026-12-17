"""Typed configuration loader for QuadPod Companion (8-DOF & 12-DOF)."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml


@dataclass
class JointConfig:
    channel: int = 0
    neutral_deg: float = 90.0
    min_deg: float = 10.0
    max_deg: float = 170.0
    trim_deg: float = 0.0
    invert: bool = False


def default_joints_for_dof(dof: int = 12) -> dict[str, JointConfig]:
    """Return default servo channel mappings for 12-DOF (Regis Hsu) or 8-DOF."""
    if dof == 8:
        return {
            "fl_hip": JointConfig(channel=0, min_deg=45.0, max_deg=135.0, invert=False),
            "fl_knee": JointConfig(channel=1, min_deg=35.0, max_deg=145.0, invert=False),
            "fr_hip": JointConfig(channel=2, min_deg=45.0, max_deg=135.0, invert=True),
            "fr_knee": JointConfig(channel=3, min_deg=35.0, max_deg=145.0, invert=True),
            "rl_hip": JointConfig(channel=4, min_deg=45.0, max_deg=135.0, invert=True),
            "rl_knee": JointConfig(channel=5, min_deg=35.0, max_deg=145.0, invert=False),
            "rr_hip": JointConfig(channel=6, min_deg=45.0, max_deg=135.0, invert=False),
            "rr_knee": JointConfig(channel=7, min_deg=35.0, max_deg=145.0, invert=True),
        }

    # Default: Regis Hsu 12-DOF Spider Robot (FR, RR, FL, RL x femur, tibia, coxa)
    channels = [
        "fr_femur", "fr_tibia", "fr_coxa",
        "rr_femur", "rr_tibia", "rr_coxa",
        "fl_femur", "fl_tibia", "fl_coxa",
        "rl_femur", "rl_tibia", "rl_coxa",
    ]
    return {
        name: JointConfig(channel=idx, min_deg=10.0, max_deg=170.0, invert=False)
        for idx, name in enumerate(channels)
    }


@dataclass
class RobotConfig:
    name: str = "Buddy"
    dof: int = 12
    personality: str = (
        "You are Buddy, a friendly, curious desktop spider robot companion. "
        "Keep replies warm and concise (1-3 short sentences)."
    )
    hardware_backend: str = "auto"
    esp32_port: str = "auto"
    esp32_baud: int = 115200
    esp32_udp_host: str = "192.168.1.50"
    esp32_udp_port: int = 4210
    pca9685_address: int = 0x40
    pca9685_channels: int = 16
    servo_min_pulse_us: int = 500
    servo_max_pulse_us: int = 2400
    joints: dict[str, JointConfig] = field(default_factory=lambda: default_joints_for_dof(12))


@dataclass
class GaitConfig:
    # 12-DOF Regis Hsu IK parameters (mm)
    length_a: float = 55.0
    length_b: float = 77.5
    length_c: float = 27.5
    x_default: float = 62.0
    y_default: float = 62.0
    z_default: float = -50.0
    z_up: float = -26.0
    z_sit: float = -24.0
    y_step: float = 40.0

    # 8-DOF angle parameters
    stand_knee_deg: float = 112.0
    sit_knee_deg: float = 75.0
    lift_offset_deg: float = -35.0
    stride_deg: float = 22.0

    # Shared interpolation timing
    step_duration_sec: float = 0.14
    interpolation_steps: int = 7


@dataclass
class VisionConfig:
    enabled: bool = True
    camera_source: int | str = 0
    width: int = 640
    height: int = 480
    flip_horizontal: bool = False
    flip_vertical: bool = False
    known_faces_dir: str = "data/faces"
    models_dir: str = "data/models"
    auto_download_models: bool = True
    sface_cosine_threshold: float = 0.38
    match_tolerance: float = 0.50
    greet_cooldown_sec: float = 60.0
    track_face_idle: bool = True
    face_deadband_px: int = 45
    yaw_track_gain: float = 0.035


@dataclass
class VoiceConfig:
    enabled: bool = True
    wake_words: list[str] = field(default_factory=lambda: ["buddy", "hey buddy", "robot"])
    require_wake_word: bool = True
    stt_backend: str = "auto"
    tts_backend: str = "auto"
    gemini_model: str = "gemini-2.5-flash"
    listen_timeout_sec: float = 4.0
    phrase_time_limit_sec: float = 8.0


@dataclass
class AppConfig:
    robot: RobotConfig = field(default_factory=RobotConfig)
    gait: GaitConfig = field(default_factory=GaitConfig)
    vision: VisionConfig = field(default_factory=VisionConfig)
    voice: VoiceConfig = field(default_factory=VoiceConfig)


def _merge_dataclass(cls: type[Any], data: dict[str, Any] | None) -> Any:
    if not data:
        return cls()
    valid = {f.name for f in cls.__dataclass_fields__.values()}
    return cls(**{k: v for k, v in data.items() if k in valid})


def load_config(path: str | Path = "config.yaml") -> AppConfig:
    """Load QuadPod Companion configuration from YAML."""
    cfg_path = Path(path)
    if not cfg_path.exists():
        return AppConfig()

    with cfg_path.open("r", encoding="utf-8") as f:
        raw: dict[str, Any] = yaml.safe_load(f) or {}

    robot_raw = dict(raw.get("robot") or {})
    joints_raw = robot_raw.pop("joints", None)
    robot_cfg = _merge_dataclass(RobotConfig, robot_raw)
    if isinstance(joints_raw, dict):
        robot_cfg.joints = {
            name: _merge_dataclass(JointConfig, jdata)
            for name, jdata in joints_raw.items()
        }
    else:
        robot_cfg.joints = default_joints_for_dof(robot_cfg.dof)

    return AppConfig(
        robot=robot_cfg,
        gait=_merge_dataclass(GaitConfig, raw.get("gait")),
        vision=_merge_dataclass(VisionConfig, raw.get("vision")),
        voice=_merge_dataclass(VoiceConfig, raw.get("voice")),
    )
