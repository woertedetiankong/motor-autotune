"""Logs simulated by BAM itself from known parameters, for testing the BAM fit (plan step B2).

Each log is one of BAM's own trajectories (``bam.trajectory``) at one firmware
kp, rolled out through BAM's model with the true parameters and resampled at
BAM's 5 ms. Noise, when asked for, is Gaussian on the position, then rounded to
a 12-bit encoder's step (2 pi / 4096 rad), as a real Feetech servo reports it.
"""

from __future__ import annotations

import math

import numpy as np

from servobench.analysis.fit_bam import DT_S, make_model, require_bam

ACTUATOR = "sts3215"
# The true parameters of the m1 model with BAM's STS3215 actuator. Every one is
# inside BAM's bounds and none at a bound; max_velocity is below the fastest goal
# speed of the trajectories, so it acts.
TRUE_M1 = {
    "kt": 0.6,
    "R": 2.5,
    "error_gain_ratio": 1.3,
    "armature": 0.004,
    "q_offset": 0.02,
    "command_delay": 0.01,
    "friction_base": 0.04,
    "friction_viscous": 0.08,
    "max_velocity": 5.0,
}
TRAJECTORIES = ("sin_sin", "up_and_down", "sin_time_square", "lift_and_drop")
ENCODER_STEP_RAD = 2 * math.pi / 4096


def simulated_logs(
    true: dict[str, float],
    *,
    kps=(8, 16, 32),
    trajectories=TRAJECTORIES,
    noise_rad: float = 0.0,
    seed: int = 0,
    model_name: str = "m1",
    mass_kg: float = 0.5,
    arm_mass_kg: float = 0.05,
    length_m: float = 0.15,
    vin_v: float = 7.4,
) -> list[dict]:
    require_bam()
    from bam.simulate import Simulator
    from bam.trajectory import trajectories as bam_trajectories

    rng = np.random.default_rng(seed)
    logs = []
    for name in trajectories:
        trajectory = bam_trajectories[name] if isinstance(name, str) else name
        name = name if isinstance(name, str) else trajectory.name
        for kp in kps:
            entries = []
            for t in np.arange(0.0, trajectory.duration, DT_S):
                goal, enable = trajectory(t)
                entries.append(
                    {
                        "timestamp": float(t),
                        "position": 0.0,
                        "speed": 0.0,
                        "goal_position": float(goal),
                        "torque_enable": bool(enable),
                    }
                )
            log = {
                "mass": mass_kg,
                "arm_mass": arm_mass_kg,
                "length": length_m,
                "kp": kp,
                "vin": vin_v,
                "motor": "simulated by BAM",
                "trajectory": name,
                "dt": DT_S,
                "entries": entries,
            }
            model = make_model(model_name, ACTUATOR, true)
            positions, speeds, _ = Simulator(model).rollout_log(log, simulate_control=True)
            for entry, position, speed in zip(entries, positions, speeds, strict=True):
                reading = float(position) + (rng.normal(0.0, noise_rad) if noise_rad else 0.0)
                if noise_rad:
                    reading = round(reading / ENCODER_STEP_RAD) * ENCODER_STEP_RAD
                entry["position"] = reading
                entry["speed"] = float(speed)
            logs.append(log)
    return logs


class SmallSine:
    """A slow sine of a few degrees with the torque on: the motor never saturates and the
    goal never moves faster than about 0.5 rad/s, so the data cannot tell kt, R and the
    error gain apart, nor show the firmware's speed limit."""

    name = "small_sine"
    duration = 6.0

    def __call__(self, t: float) -> tuple[float, bool]:
        return 0.15 * math.sin(2 * math.pi * 0.5 * t), True
