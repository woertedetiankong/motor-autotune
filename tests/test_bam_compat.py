"""export-bam checked against BAM itself (plan step B1).

Needs the bam extra, which BAM's Python pin limits to Python 3.12:

    UV_PROJECT_ENVIRONMENT=.venv-bam uv run --python 3.12 --extra bam pytest -m bam

Skipped when BAM is not installed. BAM's own ``bam.process`` script is run in a
subprocess, from a directory with nothing named ``bam`` in it.
"""

from __future__ import annotations

import math
import subprocess
import sys

import numpy as np
import pytest

from servobench import export_bam
from servobench.adapters.sim import SimConfig, SimServo
from servobench.experiments.runner import run_experiment
from servobench.experiments.spec import Step
from servobench.limits import TEMPLATE, parse_bench
from servobench.model import DEFAULT_PARAMS, PendulumLoad, ServoModel
from servobench.records import load_run, write_run

pytestmark = pytest.mark.bam
bam_logs = pytest.importorskip("bam.logs", reason="BAM is not installed (the bam extra)")
bam_testbench = pytest.importorskip("bam.testbench")
bam_simulate = pytest.importorskip("bam.simulate")
bam_model = pytest.importorskip("bam.model")

DEG = math.radians(1.0)
BENCH = parse_bench(TEMPLATE.replace('arm_mass = "0 g"', 'arm_mass = "20 g"').encode())
LOAD = PendulumLoad.from_bench(BENCH.load)
SPEC = Step(0.0, (8 * DEG, -8 * DEG), 1.0, 0.5)


@pytest.fixture(scope="module")
def processed(tmp_path_factory):
    """Three runs of one spec, exported, then resampled by BAM's own bam.process."""
    root = tmp_path_factory.mktemp("bam")
    raw, out = root / "raw", root / "processed"
    out.mkdir()
    for seed in (1, 2, 3):
        servo = SimServo(SimConfig(seed=seed), load=LOAD)
        path = write_run(run_experiment(servo, BENCH, SPEC), command="test", runs_dir=root / "runs")
        export_bam.write_log(export_bam.bam_log(load_run(path), kp=32), raw)
    subprocess.run(
        [sys.executable, "-m", "bam.process", "--raw", str(raw), "--logdir", str(out)],
        cwd=root,
        check=True,
        capture_output=True,
    )
    return bam_logs.Logs(str(out))


def test_bam_loads_every_exported_log(processed):
    assert len(processed.logs) == 3
    for log in processed.logs:
        assert log["dt"] == 0.005 and log["kp"] == 32
        assert set(log["entries"][0]) == {
            "position",
            "speed",
            "input_volts",
            "temp",
            "goal_position",
            "torque_enable",
            "timestamp",
        }


def test_bams_pendulum_matches_servobenchs_load(processed):
    pendulum = bam_testbench.Pendulum(processed.logs[0])
    assert pendulum.compute_mass(0.0, 0.0) == pytest.approx(LOAD.inertia_kg_m2)
    model = ServoModel(DEFAULT_PARAMS, LOAD)
    for q in (0.3, -1.0):
        # Both give the gravity torque on the arm, with the same sign: the
        # positive direction and the hanging-down zero are the same in both.
        assert pendulum.compute_bias(q, 0.0) == pytest.approx(model.gravity_torque_n_m(q))
        assert pendulum.compute_bias(q, 0.0) * q < 0  # it pulls back towards hanging


def test_bam_replays_every_log_and_batches_them(processed, capsys):
    model = bam_model.load_model(motor_name="feetech_sts3215_7_4V", model="m6")
    for log in processed.logs:
        positions, _, _ = bam_simulate.Simulator(model).rollout_log(log, simulate_control=True)
        assert len(positions) == len(log["entries"])
        assert np.all(np.isfinite(positions))
    batch = processed.make_batch()
    assert "significantly different lengths" not in capsys.readouterr().out
    lengths = [len(log["entries"]) for log in processed.logs]
    assert len(batch["entries"]) == min(lengths) and max(lengths) - min(lengths) <= 1
