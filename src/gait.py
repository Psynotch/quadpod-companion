"""8-DOF QuadPod static crawl gait engine and expressive personality animations."""

from __future__ import annotations

from dataclasses import dataclass

from src.config import GaitConfig
from src.servos import ServoController

LEGS = ("fl", "rr", "fr", "rl")
LEFT_LEGS = ("fl", "rl")
RIGHT_LEGS = ("fr", "rr")


@dataclass(frozen=True)
class CrawlStep:
    """Single keyframe in an 8-DOF gait cycle."""

    targets: dict[str, float]


class QuadpodGait:
    """Generates smooth postures, 4-beat crawl gaits, turns, and friendly gestures."""

    def __init__(self, servos: ServoController, cfg: GaitConfig) -> None:
        self.servos = servos
        self.cfg = cfg

    def stand_pose(self) -> dict[str, float]:
        pose: dict[str, float] = {}
        for leg in LEGS:
            pose[f"{leg}_hip"] = 90.0
            pose[f"{leg}_knee"] = self.cfg.stand_knee_deg
        return pose

    def sit_pose(self) -> dict[str, float]:
        pose: dict[str, float] = {}
        for leg in LEGS:
            pose[f"{leg}_hip"] = 90.0
            pose[f"{leg}_knee"] = self.cfg.sit_knee_deg
        return pose

    def stand(self, duration_sec: float = 0.35) -> None:
        self.servos.move_smooth(
            self.stand_pose(),
            duration_sec=duration_sec,
            steps=max(4, self.cfg.interpolation_steps),
        )

    def sit(self, duration_sec: float = 0.4) -> None:
        self.servos.move_smooth(
            self.sit_pose(),
            duration_sec=duration_sec,
            steps=max(4, self.cfg.interpolation_steps),
        )

    def build_crawl_sequence(
        self,
        direction: float = 1.0,
        turn: float = 0.0,
    ) -> list[CrawlStep]:
        """Build one complete 4-leg static crawl cycle (FL -> RR -> FR -> RL).

        Three legs stay planted at all times so SG90 servos stay stable.
        - direction: +1.0 forward, -1.0 backward, 0.0 in-place turn
        - turn: +1.0 turn right, -1.0 turn left, 0.0 straight
        """
        s = self.cfg.stride_deg
        k_stand = self.cfg.stand_knee_deg
        k_lift = k_stand + self.cfg.lift_offset_deg

        def leg_sign(leg: str) -> float:
            side_turn = turn if leg in LEFT_LEGS else -turn
            val = direction + side_turn
            return max(-1.0, min(1.0, val))

        # Initial hip offsets before Phase 0 (FL swings first from -S -> +S)
        hip_offsets = {
            "fl": -s * leg_sign("fl"),
            "rr": (-s / 3.0) * leg_sign("rr"),
            "fr": (s / 3.0) * leg_sign("fr"),
            "rl": s * leg_sign("rl"),
        }

        sequence: list[CrawlStep] = []

        for swing_leg in LEGS:
            # 1. Lift the swing leg off the ground
            lift_targets = {f"{swing_leg}_knee": k_lift}
            sequence.append(CrawlStep(lift_targets))

            # 2. Swing lifted leg forward while planted legs push backward evenly
            sweep_targets: dict[str, float] = {}
            for leg in LEGS:
                sign = leg_sign(leg)
                if leg == swing_leg:
                    hip_offsets[leg] = s * sign
                else:
                    hip_offsets[leg] -= (2.0 * s / 3.0) * sign
                sweep_targets[f"{leg}_hip"] = 90.0 + hip_offsets[leg]
            sequence.append(CrawlStep(sweep_targets))

            # 3. Plant the swing leg back onto the ground
            sequence.append(CrawlStep({f"{swing_leg}_knee": k_stand}))

        return sequence

    def _run_sequence(self, steps: list[CrawlStep], cycles: int = 1) -> None:
        self.stand(duration_sec=min(0.25, self.cfg.step_duration_sec * 1.5))
        for _ in range(max(1, cycles)):
            for keyframe in steps:
                self.servos.move_smooth(
                    keyframe.targets,
                    duration_sec=self.cfg.step_duration_sec,
                    steps=self.cfg.interpolation_steps,
                )

    def walk_forward(self, cycles: int = 2) -> None:
        self._run_sequence(self.build_crawl_sequence(direction=1.0, turn=0.0), cycles=cycles)
        self.stand(duration_sec=0.2)

    def walk_backward(self, cycles: int = 2) -> None:
        self._run_sequence(self.build_crawl_sequence(direction=-1.0, turn=0.0), cycles=cycles)
        self.stand(duration_sec=0.2)

    def turn_left(self, cycles: int = 2) -> None:
        self._run_sequence(self.build_crawl_sequence(direction=0.0, turn=-1.0), cycles=cycles)
        self.stand(duration_sec=0.2)

    def turn_right(self, cycles: int = 2) -> None:
        self._run_sequence(self.build_crawl_sequence(direction=0.0, turn=1.0), cycles=cycles)
        self.stand(duration_sec=0.2)

    def look_yaw(self, delta_deg: float, duration_sec: float = 0.08) -> None:
        """Gently yaw the body horizontally on planted legs to keep a face centered."""
        targets: dict[str, float] = {}
        current = self.servos.angles
        for leg in LEFT_LEGS:
            targets[f"{leg}_hip"] = current[f"{leg}_hip"] - delta_deg
        for leg in RIGHT_LEGS:
            targets[f"{leg}_hip"] = current[f"{leg}_hip"] + delta_deg
        self.servos.move_smooth(targets, duration_sec=duration_sec, steps=3)

    def wave_hello(self) -> None:
        """Friendly gesture: balance on 3 legs, lift front-right leg, and wave."""
        self.stand(duration_sec=0.25)
        k_stand = self.cfg.stand_knee_deg
        k_wave = k_stand + self.cfg.lift_offset_deg - 10.0

        # Shift rear-left & front-left knees slightly firmer, lift FR
        self.servos.move_smooth({"fr_knee": k_wave}, duration_sec=0.2, steps=6)
        for _ in range(3):
            self.servos.move_smooth({"fr_hip": 120.0}, duration_sec=0.14, steps=5)
            self.servos.move_smooth({"fr_hip": 70.0}, duration_sec=0.14, steps=5)
        self.servos.move_smooth({"fr_hip": 90.0, "fr_knee": k_stand}, duration_sec=0.25, steps=6)

    def happy_wiggle(self) -> None:
        """Playful body wiggle & bounce when greeting a known friend."""
        self.stand(duration_sec=0.2)
        k_stand = self.cfg.stand_knee_deg
        for _ in range(2):
            self.servos.move_smooth(
                {"fl_hip": 75.0, "rl_hip": 75.0, "fr_hip": 105.0, "rr_hip": 105.0},
                duration_sec=0.15,
                steps=5,
            )
            self.servos.move_smooth(
                {"fl_hip": 105.0, "rl_hip": 105.0, "fr_hip": 75.0, "rr_hip": 75.0},
                duration_sec=0.15,
                steps=5,
            )
        self.servos.move_smooth(
            {
                "fl_hip": 90.0,
                "rl_hip": 90.0,
                "fr_hip": 90.0,
                "rr_hip": 90.0,
                "fl_knee": k_stand - 10.0,
                "fr_knee": k_stand - 10.0,
            },
            duration_sec=0.15,
            steps=5,
        )
        self.stand(duration_sec=0.2)
