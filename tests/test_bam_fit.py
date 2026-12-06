"""fit-bam against BAM itself (plan step B2): logs simulated by BAM from known parameters.

Needs the bam extra (Python 3.12):

    UV_PROJECT_ENVIRONMENT=.venv-bam uv run --python 3.12 --extra bam pytest -m bam

The "Done when" checks of step B2: every parameter the data determine is
recovered within 10 % without noise and 20 % with noise; every parameter they
cannot determine is reported as not identifiable, with no value and no BAM
parameters file; with parameters held fixed, the rest are recovered and the
fixed ones are listed with their source.
"""

from __future__ import annotations

import json
import math
import subprocess
import sys

import pytest

from servobench import cli, export_bam
from servobench.adapters.sim import SimConfig, SimServo
from servobench.analysis import fit_bam as fb
from servobench.experiments.runner import run_experiment
from servobench.experiments.spec import Step
from servobench.limits import TEMPLATE, parse_bench
from servobench.model import PendulumLoad
from servobench.records import load_run, write_run

pytestmark = pytest.mark.bam
pytest.importorskip("bam.simulate", reason="BAM is not installed (the bam extra)")

from bam_support import ACTUATOR, TRUE_M1, SmallSine, simulated_logs  # noqa: E402

STARTS = 6
NOISE_RAD = math.radians(0.1)


def split(logs, holdout_kp=32):
    return (
        [log for log in logs if log["kp"] != holdout_kp],
        [log for log in logs if log["kp"] == holdout_kp],
    )


def assert_recovered(result, true, tolerance, names=None):
    for name in names or true:
        estimate = result.estimates[name]
        assert estimate.status == fb.IDENTIFIABLE, (name, estimate.reason)
        assert estimate.value == pytest.approx(true[name], rel=tolerance), name


@pytest.fixture(scope="module")
def exact():
    train, holdout = split(simulated_logs(TRUE_M1, seed=1))
    return fb.fit_bam(train, holdout, model_name="m1", actuator=ACTUATOR, starts=STARTS)


@pytest.fixture(scope="module")
def noisy():
    train, holdout = split(simulated_logs(TRUE_M1, noise_rad=NOISE_RAD, seed=1))
    return fb.fit_bam(train, holdout, model_name="m1", actuator=ACTUATOR, starts=STARTS)


@pytest.fixture(scope="module")
def small():
    logs = simulated_logs(TRUE_M1, trajectories=(SmallSine(),), noise_rad=NOISE_RAD, seed=2)
    return split(logs)


def test_without_noise_every_parameter_is_recovered_within_10_percent(exact):
    assert_recovered(exact, TRUE_M1, 0.10)
    assert exact.holdout_mae_rad < math.radians(0.01) < exact.initial_holdout_mae_rad


def test_with_noise_every_parameter_is_recovered_within_20_percent(noisy):
    assert_recovered(noisy, TRUE_M1, 0.20)
    # The uncertainty is honest: each value within three of its standard uncertainties.
    for name, estimate in noisy.estimates.items():
        assert abs(estimate.value - TRUE_M1[name]) <= 3 * estimate.uncertainty, name
    # The held-out error is about the noise, far below BAM's initial values'.
    assert noisy.holdout_mae_rad < 2 * NOISE_RAD < noisy.initial_holdout_mae_rad


def test_the_parameters_file_loads_in_bam_and_reproduces_the_fit(noisy, tmp_path):
    from bam.model import load_model

    params = noisy.bam_params()
    assert params["model"] == "m1" and params["actuator"] == ACTUATOR
    path = tmp_path / "params.json"
    path.write_text(json.dumps(params))
    loaded = load_model(str(path)).get_parameters()
    for name, value in noisy.best_values.items():
        assert loaded[name].value == pytest.approx(value)


def test_what_the_data_cannot_determine_is_reported_not_guessed(small):
    result = fb.fit_bam(*small, model_name="m1", actuator=ACTUATOR, starts=STARTS)
    tangled = ("kt", "R", "error_gain_ratio", "friction_viscous")
    for name in tangled:
        estimate = result.estimates[name]
        assert estimate.status == fb.NOT_IDENTIFIABLE and estimate.value is None, name
        others = [other for other in tangled if other != name]
        assert all(other in estimate.reason for other in others), estimate.reason
    assert result.estimates["max_velocity"].status == fb.NOT_IDENTIFIABLE
    assert result.bam_params() is None
    assert_recovered(
        result, TRUE_M1, 0.20, ("armature", "q_offset", "command_delay", "friction_base")
    )


def test_fixing_what_cannot_be_determined_lets_the_rest_be_found(small):
    fixed = {
        name: fb.Fixed(TRUE_M1[name], "the simulation's true value")
        for name in ("kt", "R", "max_velocity")
    }
    result = fb.fit_bam(*small, model_name="m1", actuator=ACTUATOR, fixed=fixed, starts=STARTS)
    for name in fixed:
        estimate = result.estimates[name]
        assert estimate.status == fb.FIXED and estimate.source == "the simulation's true value"
        assert estimate.value == TRUE_M1[name]
    rest = [name for name in TRUE_M1 if name not in fixed]
    assert_recovered(result, TRUE_M1, 0.20, rest)
    assert result.bam_params()["kt"] == TRUE_M1["kt"]


def test_resample_matches_bam_process(tmp_path):
    raw_dir, out_dir = tmp_path / "raw", tmp_path / "out"
    out_dir.mkdir()
    bench = parse_bench(TEMPLATE.encode())
    servo = SimServo(SimConfig(seed=4), load=PendulumLoad.from_bench(bench.load))
    path = write_run(
        run_experiment(servo, bench, Step(0.0, (0.1, -0.1), 1.0, 0.5)),
        command="test",
        runs_dir=tmp_path / "runs",
    )
    written = export_bam.write_log(export_bam.bam_log(load_run(path), kp=32), raw_dir)
    subprocess.run(
        [sys.executable, "-m", "bam.process", "--raw", str(raw_dir), "--logdir", str(out_dir)],
        cwd=tmp_path,
        check=True,
        capture_output=True,
    )
    theirs = json.loads((out_dir / written.name).read_text())
    ours = fb.resample(json.loads(written.read_text()))
    assert len(ours["entries"]) == len(theirs["entries"])
    for a, b in zip(ours["entries"], theirs["entries"], strict=True):
        assert a.keys() == b.keys()
        for key in a:
            assert a[key] == pytest.approx(b[key]), key


def test_the_command_fits_exported_simulated_runs(tmp_path, capsys):
    """Done when: on servobench runs exported by B1, fit-bam exits 0 and lists its files."""
    bench = parse_bench(TEMPLATE.encode())
    raw = tmp_path / "raw"
    for seed in (1, 2, 3):
        servo = SimServo(SimConfig(seed=seed), load=PendulumLoad.from_bench(bench.load))
        result = run_experiment(servo, bench, Step(0.0, (0.15, -0.15), 1.0, 0.5))
        path = write_run(result, command="test", runs_dir=tmp_path / "runs")
        export_bam.write_log(export_bam.bam_log(load_run(path), kp=32), raw)
    out = tmp_path / "fit"
    argv = ["fit-bam", "--json", "--model", "m1", "--actuator", ACTUATOR, "--starts", "2"]
    assert cli.main([*argv, "--out", str(out), str(raw)]) == 0
    printed = json.loads(capsys.readouterr().out)
    assert printed["verdict"] in ("pass", "partial")
    assert str(out / "fit.json") in printed["files"]
    assert str(out / "holdout_overlay.png") in printed["files"]
    assert printed["metrics"]["holdout_mae_rad"] > 0
    assert "last log by file name" in printed["metrics"]["holdout_rule"]
    report = json.loads((out / "fit.json").read_text())
    assert report["parameters"].keys() == printed["metrics"]["parameters"].keys()
    # A parameters file only when every fitted parameter is identifiable.
    assert ((out / "bam_params.json").exists()) == printed["metrics"]["all_identifiable"]
