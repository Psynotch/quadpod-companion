"""Regis Hsu 12-DOF Spider Robot Inverse Kinematics & Gait Engine (SG90 / MG90S).

Matches the classic Instructables "DIY Spider Robot (Quad robot, Quadruped)"
3-DOF-per-leg geometry:
  - length_a = 55.0 mm (femur)
  - length_b = 77.5 mm (tibia)
  - length_c = 27.5 mm (coxa)

Leg mapping:
  - fr (0): Front-Right
  - rr (1): Rear-Right
  - fl (2): Front-Left
  - rl (3): Rear-Left
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from src.config import GaitConfig
from src.servos import ServoController

LEGS_12DOF = ("fr", "rr", "fl", "rl")
LEG_INDEX = {"fr": 0, "rr": 1, "fl": 2, "rl": 3}


@dataclass(frozen=True)
class SpiderGeometry:
    """Link lengths (mm) and default foot coordinates for Regis Hsu's 12-DOF spider."""

    length_a: float = 55.0
    length_b: float = 77.5
    length_c: float = 27.5
    x_default: float = 62.0
    y_default: float = 62.0
    z_default: float = -50.0
    z_up: float = -26.0
    z_sit: float = -24.0
    y_step: float = 40.0


def cartesian_to_polar(
    x: float,
    y: float,
    z: float,
    geom: SpiderGeometry | None = None,
) -> tuple[float, float, float]:
    """Convert foot (x, y, z) in mm to IK joint angles (alpha, beta, gamma) in degrees."""
    g = geom or SpiderGeometry()
    w = (1.0 if x >= 0.0 else -1.0) * math.hypot(x, y)
    v = w - g.length_c
    r = max(1e-6, math.hypot(v, z))

    cos_alpha = (g.length_a**2 - g.length_b**2 + v**2 + z**2) / (2.0 * g.length_a * r)
    cos_alpha = max(-1.0, min(1.0, cos_alpha))
    alpha = math.degrees(math.atan2(z, v) + math.acos(cos_alpha))

    cos_beta = (g.length_a**2 + g.length_b**2 - v**2 - z**2) / (2.0 * g.length_a * g.length_b)
    cos_beta = max(-1.0, min(1.0, cos_beta))
    beta = math.degrees(math.acos(cos_beta))

    gamma = math.degrees(math.atan2(y, x) if w >= 0.0 else math.atan2(-y, -x))
    return alpha, beta, gamma


def polar_to_servo(leg: str, alpha: float, beta: float, gamma: float) -> tuple[float, float, float]:
    """Map IK angles (alpha, beta, gamma) to logical servo angles (femur, tibia, coxa)."""
    idx = LEG_INDEX[leg]
    if idx in (0, 3):  # fr (0) and rl (3)
        femur = 90.0 - alpha
        tibia = beta
        coxa = gamma + 90.0
    else:              # rr (1) and fl (2)
        femur = alpha + 90.0
        tibia = 180.0 - beta
        coxa = 90.0 - gamma
    return femur, tibia, coxa


class Spider12DOFGait:
    """Inverse-kinematics gait & personality animations for the 12-DOF Regis Hsu spider."""

    def __init__(
        self,
        servos: ServoController,
        cfg: GaitConfig,
        geom: SpiderGeometry | None = None,
    ) -> None:
        self.servos = servos
        self.cfg = cfg
        self.geom = geom or SpiderGeometry()
        self._sites: dict[str, tuple[float, float, float]] = {
            leg: (self.geom.x_default, self.geom.y_default, self.geom.z_default)
            for leg in LEGS_12DOF
        }

    def _sites_to_joints(
        self,
        sites: dict[str, tuple[float, float, float]],
    ) -> dict[str, float]:
        targets: dict[str, float] = {}
        for leg, (x, y, z) in sites.items():
            alpha, beta, gamma = cartesian_to_polar(x, y, z, self.geom)
            femur, tibia, coxa = polar_to_servo(leg, alpha, beta, gamma)
            targets[f"{leg}_femur"] = femur
            targets[f"{leg}_tibia"] = tibia
            targets[f"{leg}_coxa"] = coxa
        return targets

    def _move_sites(
        self,
        updates: dict[str, tuple[float, float, float]],
        duration_sec: float,
    ) -> None:
        self._sites.update(updates)
        targets = self._sites_to_joints(self._sites)
        self.servos.move_smooth(
            targets,
            duration_sec=duration_sec,
            steps=max(4, self.cfg.interpolation_steps),
        )

    def stand_pose(self) -> dict[str, float]:
        sites = {
            leg: (self.geom.x_default, self.geom.y_default, self.geom.z_default)
            for leg in LEGS_12DOF
        }
        return self._sites_to_joints(sites)

    def sit_pose(self) -> dict[str, float]:
        sites = {
            leg: (self.geom.x_default, self.geom.y_default, self.geom.z_sit)
            for leg in LEGS_12DOF
        }
        return self._sites_to_joints(sites)

    def stand(self, duration_sec: float = 0.35) -> None:
        self._move_sites(
            {leg: (self.geom.x_default, self.geom.y_default, self.geom.z_default) for leg in LEGS_12DOF},
            duration_sec=duration_sec,
        )

    def sit(self, duration_sec: float = 0.4) -> None:
        self._move_sites(
            {leg: (self.geom.x_default, self.geom.y_default, self.geom.z_sit) for leg in LEGS_12DOF},
            duration_sec=duration_sec,
        )

    def build_crawl_sites(
        self,
        direction: float = 1.0,
        turn: float = 0.0,
    ) -> list[dict[str, tuple[float, float, float]]]:
        """Build 4-leg static crawl keyframes in Cartesian foot coordinates."""
        g = self.geom
        half_s = g.y_step / 2.0
        order = ("fr", "rl", "fl", "rr")

        # For front legs (fr, fl), +y moves foot toward nose.
        # For rear legs (rr, rl), -y moves foot toward nose.
        def leg_y_dir(leg: str) -> float:
            is_front = leg in ("fr", "fl")
            is_left = leg in ("fl", "rl")
            fwd = 1.0 if is_front else -1.0
            rot = (-1.0 if is_left else 1.0) if is_front else (1.0 if is_left else -1.0)
            # Combine forward/back + yaw turn
            val = direction * fwd + turn * rot
            return max(-1.0, min(1.0, val))

        y_offsets = {
            "fr": -half_s * leg_y_dir("fr"),
            "rl": (-half_s / 3.0) * leg_y_dir("rl"),
            "fl": (half_s / 3.0) * leg_y_dir("fl"),
            "rr": half_s * leg_y_dir("rr"),
        }

        frames: list[dict[str, tuple[float, float, float]]] = []
        for swing_leg in order:
            # 1. Lift swing leg
            lift_frame = {
                leg: (g.x_default, g.y_default + y_offsets[leg], g.z_up if leg == swing_leg else g.z_default)
                for leg in LEGS_12DOF
            }
            frames.append(lift_frame)

            # 2. Swing lifted leg forward while planted legs push evenly
            for leg in LEGS_12DOF:
                sign = leg_y_dir(leg)
                if leg == swing_leg:
                    y_offsets[leg] = half_s * sign
                else:
                    y_offsets[leg] -= (2.0 * half_s / 3.0) * sign
            sweep_frame = {
                leg: (g.x_default, g.y_default + y_offsets[leg], g.z_up if leg == swing_leg else g.z_default)
                for leg in LEGS_12DOF
            }
            frames.append(sweep_frame)

            # 3. Plant swing leg back down
            plant_frame = {
                leg: (g.x_default, g.y_default + y_offsets[leg], g.z_default)
                for leg in LEGS_12DOF
            }
            frames.append(plant_frame)

        return frames

    def _run_crawl(self, direction: float, turn: float, cycles: int) -> None:
        frames = self.build_crawl_sites(direction=direction, turn=turn)
        self.stand(duration_sec=0.2)
        for _ in range(max(1, cycles)):
            for frame in frames:
                self._move_sites(frame, duration_sec=self.cfg.step_duration_sec)
        self.stand(duration_sec=0.2)

    def walk_forward(self, cycles: int = 2) -> None:
        self._run_crawl(direction=1.0, turn=0.0, cycles=cycles)

    def walk_backward(self, cycles: int = 2) -> None:
        self._run_crawl(direction=-1.0, turn=0.0, cycles=cycles)

    def turn_left(self, cycles: int = 2) -> None:
        self._run_crawl(direction=0.0, turn=-1.0, cycles=cycles)

    def turn_right(self, cycles: int = 2) -> None:
        self._run_crawl(direction=0.0, turn=1.0, cycles=cycles)

    def look_yaw(self, delta_deg: float, duration_sec: float = 0.08) -> None:
        """Gently twist all 4 coxa joints while planted to look toward a face."""
        current = self.servos.angles
        targets = {f"{leg}_coxa": current[f"{leg}_coxa"] + delta_deg for leg in LEGS_12DOF}
        self.servos.move_smooth(targets, duration_sec=duration_sec, steps=3)

    def wave_hello(self) -> None:
        """Balance on 3 legs, raise front-right leg high, and wave hello."""
        g = self.geom
        self.stand(duration_sec=0.25)
        self._move_sites({"fr": (55.0, 90.0, 12.0)}, duration_sec=0.22)
        for _ in range(3):
            self._move_sites({"fr": (55.0, 95.0, 15.0)}, duration_sec=0.14)
            self._move_sites({"fr": (55.0, 42.0, 15.0)}, duration_sec=0.14)
        self.stand(duration_sec=0.25)

    def happy_wiggle(self) -> None:
        """Playful 3D body sway & bounce when greeting a friend."""
        g = self.geom
        self.stand(duration_sec=0.2)
        for _ in range(2):
            self._move_sites(
                {
                    "fr": (g.x_default - 14.0, g.y_default, g.z_default),
                    "rr": (g.x_default - 14.0, g.y_default, g.z_default),
                    "fl": (g.x_default + 14.0, g.y_default, g.z_default),
                    "rl": (g.x_default + 14.0, g.y_default, g.z_default),
                },
                duration_sec=0.15,
            )
            self._move_sites(
                {
                    "fr": (g.x_default + 14.0, g.y_default, g.z_default),
                    "rr": (g.x_default + 14.0, g.y_default, g.z_default),
                    "fl": (g.x_default - 14.0, g.y_default, g.z_default),
                    "rl": (g.x_default - 14.0, g.y_default, g.z_default),
                },
                duration_sec=0.15,
            )
        self._move_sites(
            {leg: (g.x_default, g.y_default, g.z_default + 16.0) for leg in LEGS_12DOF},
            duration_sec=0.15,
        )
        self.stand(duration_sec=0.2)

    def hand_shake(self) -> None:
        """Extend front-right leg and shake up and down."""
        g = self.geom
        self.stand(duration_sec=0.22)
        self._move_sites({"fr": (g.x_default - 25.0, g.y_default + 25.0, 20.0)}, duration_sec=0.22)
        for _ in range(3):
            self._move_sites({"fr": (g.x_default - 25.0, g.y_default + 25.0, 42.0)}, duration_sec=0.14)
            self._move_sites({"fr": (g.x_default - 25.0, g.y_default + 25.0, 8.0)}, duration_sec=0.14)
        self.stand(duration_sec=0.25)

    def body_dance(self) -> None:
        """Rhythmic forward-back tilt dance inspired by Regis Hsu's Program1.ino."""
        g = self.geom
        self.stand(duration_sec=0.2)
        self._move_sites(
            {
                "fr": (g.x_default, g.y_default, g.z_default - 18.0),
                "fl": (g.x_default, g.y_default, g.z_default - 18.0),
                "rr": (g.x_default, g.y_default, g.z_default + 12.0),
                "rl": (g.x_default, g.y_default, g.z_default + 12.0),
            },
            duration_sec=0.2,
        )
        for _ in range(4):
            self._move_sites(
                {leg: (g.x_default, g.y_default + (20.0 if leg in ("fr", "fl") else -20.0), g.z_default) for leg in LEGS_12DOF},
                duration_sec=0.15,
            )
            self._move_sites(
                {leg: (g.x_default, g.y_default + (-20.0 if leg in ("fr", "fl") else 20.0), g.z_default) for leg in LEGS_12DOF},
                duration_sec=0.15,
            )
        self.stand(duration_sec=0.22)
