"""export-bam: run records as BAM raw logs (plan step B1). These tests do not need BAM.

tests/test_bam_compat.py checks the same files against BAM itself.
"""

from __future__ import annotations

import dataclasses
import json
import math
import statistics

import pytest

from servobench import cli, export_bam
from servobench.adapters.sim import SimConfig, SimServo
from servobench.contract import POSITION, VOLTAGE
from servobench.experiments.runner import run_experiment
from servobench.experiments.spec import Hold, Step
from servobench.limits import TEMPLATE, parse_bench
from servobench.model import PendulumLoad
from servobench.records import RUN_FILE, load_run, write_command_record, write_run

DEG = math.radians(1.0)
ARM_BENCH = parse_bench(TEMPLATE.replace('arm_mass = "0 g"', 'arm_mass = "20 g"').encode())
STEP = Step(0.0, (8 * DEG, -8 * DEG), 1.0, 0.5)


def servo(bench, *faults):
    return SimServo(
        SimConfig(faults=frozenset(faults), seed=3), load=PendulumLoad.from_bench(bench.load)
    )


def run(tmp_path, bench=ARM_BENCH, spec=STEP, *faults):
    result = run_experiment(servo(bench, *faults), bench, spec)
    return write_run(result, command="test", runs_dir=tmp_path / "runs"), result


@pytest.fixture(scope="module")
def step_run(tmp_path_factory):
    return run(tmp_path_factory.mktemp("step"))


def test_header_is_the_load_kp_and_supply_in_bams_units(step_run):
    path, result = step_run
    log = export_bam.bam_log(load_run(path), kp=32)
    data = log.data
    assert data["mass"] == pytest.approx(0.05)  # kg, the tip mass
    assert data["arm_mass"] == pytest.approx(0.02)  # kg
    assert data["length"] == pytest.approx(0.1)  # m
    assert data["kp"] == 32 and data["kp_source"] == export_bam.KP_GIVEN
    voltages = [s.values[VOLTAGE] for s in result.trace.samples[1:]]
    assert data["vin"] == pytest.approx(statistics.median(voltages))
    assert data["trajectory"] == "servobench-step"
    assert data["motor"] == result.description.identity.model
    assert data["simulated"] is True
    assert data["servobench_run"] == path.name
    assert log.name == path.name + ".json"


def test_entries_are_the_real_runs_samples_in_rad_and_s(step_run):
    path, result = step_run
    entries = export_bam.bam_log(load_run(path), kp=32).data["entries"]
    samples = result.trace.samples
    assert len(entries) == len(samples)
    assert entries[0]["timestamp"] == 0.0
    for entry, sample in zip(entries, samples, strict=True):
        assert entry["timestamp"] == pytest.approx(sample.t_s - samples[0].t_s)
        assert entry["position"] == sample.values[POSITION]  # rad, not converted
        assert entry["speed"] == sample.values["velocity_rad_s"]
        assert entry["input_volts"] == sample.values[VOLTAGE]
        assert entry["temp"] == sample.values["temperature_degc"]
        assert "load" not in entry
    times = [entry["timestamp"] for entry in entries]
    assert times == sorted(times)
    # The step reaches 8 deg: the positions are radians, not degrees.
    assert max(entry["position"] for entry in entries) == pytest.approx(8 * DEG, abs=1.5 * DEG)


def test_torque_enable_follows_the_enable_and_the_safe_state(step_run):
    path, result = step_run
    entries = export_bam.bam_log(load_run(path), kp=32).data["entries"]
    trace = result.trace
    assert entries[0]["torque_enable"] is False  # the reading just before enable
    for entry, sample in zip(entries, trace.samples, strict=True):
        expected = sample.t_s >= trace.t_enable_s and sample.t_s < result.safe_state.t_s
        assert entry["torque_enable"] is expected


def test_goal_is_the_latest_command_or_what_enable_held(step_run):
    path, result = step_run
    entries = export_bam.bam_log(load_run(path), kp=32).data["entries"]
    trace = result.trace
    commands = [c for c in trace.commands if c.name == POSITION]
    for entry, sample in zip(entries, trace.samples, strict=True):
        sent = [c.value for c in commands if c.t_s <= sample.t_s]
        expected = sent[-1] if sent else trace.enable_position_rad
        assert entry["goal_position"] == expected
    assert {entry["goal_position"] for entry in entries} >= {8 * DEG, -8 * DEG}


def test_a_safe_state_moment_turns_torque_enable_off(step_run):
    path, result = step_run
    record = load_run(path)
    cut_s = result.trace.samples[len(result.trace.samples) // 2].t_s
    safe = dataclasses.replace(record.safe_state, t_s=cut_s)
    entries = export_bam.bam_log(dataclasses.replace(record, safe_state=safe), kp=1).data["entries"]
    for entry, sample in zip(entries, result.trace.samples, strict=True):
        if sample.t_s >= cut_s:
            assert entry["torque_enable"] is False


@pytest.mark.parametrize("kp", [-1, 1.5, True, "32", None])
def test_kp_must_be_a_whole_register_value(step_run, kp):
    path, _ = step_run
    with pytest.raises(ValueError, match="raw register value"):
        export_bam.bam_log(load_run(path), kp=kp)


def test_an_aborted_run_is_refused(tmp_path):
    path, _ = run(tmp_path, ARM_BENCH, Hold(0.0, 25.0), "overheating")
    with pytest.raises(export_bam.ExportRefused, match="did not complete"):
        export_bam.bam_log(load_run(path), kp=32)


def test_a_run_without_a_load_is_refused(tmp_path):
    start = TEMPLATE.index("[load]")
    end = TEMPLATE.index("[sim]")
    bench = parse_bench((TEMPLATE[:start] + TEMPLATE[end:]).encode())
    result = run_experiment(SimServo(SimConfig(seed=3)), bench, STEP)
    path = write_run(result, command="test", runs_dir=tmp_path)
    with pytest.raises(export_bam.ExportRefused, match=r"no \[load\]"):
        export_bam.bam_log(load_run(path), kp=32)


def test_a_record_from_before_the_load_was_kept_is_refused(tmp_path):
    path, _ = run(tmp_path)
    info = json.loads((path / RUN_FILE).read_text())
    del info["bench"]["load"]
    (path / RUN_FILE).write_text(json.dumps(info))
    with pytest.raises(export_bam.ExportRefused, match="before run records kept the load"):
        export_bam.bam_log(load_run(path), kp=32)


def test_a_run_without_supply_voltage_is_refused(step_run):
    path, _ = step_run
    record = load_run(path)
    samples = tuple(
        dataclasses.replace(s, values={k: v for k, v in s.values.items() if k != VOLTAGE})
        for s in record.trace.samples
    )
    record = dataclasses.replace(record, trace=dataclasses.replace(record.trace, samples=samples))
    with pytest.raises(export_bam.ExportRefused, match="vin"):
        export_bam.bam_log(record, kp=32)


def test_a_signal_missing_from_some_samples_is_left_out_and_said(step_run):
    path, _ = step_run
    record = load_run(path)
    first, *rest = record.trace.samples
    first = dataclasses.replace(
        first, values={k: v for k, v in first.values.items() if k != "velocity_rad_s"}
    )
    record = dataclasses.replace(
        record, trace=dataclasses.replace(record.trace, samples=(first, *rest))
    )
    log = export_bam.bam_log(record, kp=32)
    assert "speed" not in log.data["entries"][0]
    assert any(note.startswith("speed (rad/s) left out") for note in log.notes)


def test_a_command_record_exports_its_parts(tmp_path, step_run):
    first, _ = run(tmp_path)
    second, _ = run(tmp_path)
    command_dir = tmp_path / "runs" / "20261206T000000Z-characterize-sim-1"
    command_dir.mkdir()
    write_command_record(
        command_dir,
        command="characterize",
        bench=ARM_BENCH,
        description=None,
        verdict="pass",
        summary="test",
        parts=[first, second],
    )
    assert export_bam.expand([command_dir]) == [first, second]
    info = json.loads((command_dir / RUN_FILE).read_text())
    assert info["bench"]["load"]["arm_mass_kg"] == pytest.approx(0.02)


def test_the_command_writes_one_file_per_run_and_never_overwrites(tmp_path, capsys):
    first, _ = run(tmp_path)
    second, _ = run(tmp_path)
    out = tmp_path / "bam_raw"
    argv = ["export-bam", "--json", "--kp", "16", "--out", str(out), str(first), str(second)]
    assert cli.main(argv) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["verdict"] == "pass"
    assert sorted(p.name for p in out.iterdir()) == sorted(
        [first.name + ".json", second.name + ".json"]
    )
    written = json.loads((out / (first.name + ".json")).read_text())
    assert written["kp"] == 16
    # Two runs of one spec last the same, within one of BAM's 5 ms steps.
    assert result["metrics"]["batch_notes"] == []

    assert cli.main(argv) == 2  # both files exist: nothing exported
    again = json.loads(capsys.readouterr().out)
    assert again["verdict"] == "refused"
    assert "already exists" in again["metrics"]["refused"][0]["reason"]
    assert json.loads((out / (first.name + ".json")).read_text()) == written


def test_the_command_says_when_some_runs_are_refused_and_lengths_differ(tmp_path, capsys):
    good, _ = run(tmp_path)
    longer, _ = run(tmp_path, ARM_BENCH, Step(0.0, (8 * DEG, -8 * DEG, 6 * DEG), 1.0, 0.5))
    aborted, _ = run(tmp_path, ARM_BENCH, Hold(0.0, 25.0), "overheating")
    out = tmp_path / "out"
    argv = [
        "export-bam",
        "--json",
        "--kp",
        "8",
        "--out",
        str(out),
        str(good),
        str(longer),
        str(aborted),
    ]
    assert cli.main(argv) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["verdict"] == "partial"
    assert [item["run_dir"] for item in result["metrics"]["refused"]] == [str(aborted)]
    assert "fits a batch only up to the shortest" in result["metrics"]["batch_notes"][0]


def test_kp_is_required_on_the_command_line(tmp_path, capsys):
    assert cli.main(["export-bam", str(tmp_path)]) == 2
    assert "the following arguments are required: --kp" in capsys.readouterr().err
