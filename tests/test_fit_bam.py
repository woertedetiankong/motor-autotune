"""fit-bam without BAM installed: arguments, units, resampling and the split (plan step B2).

tests/test_bam_fit.py runs the fit itself, against BAM.
"""

from __future__ import annotations

import importlib.util
import json
import math

import pytest

from servobench import cli
from servobench.analysis import fit_bam as fb
from servobench.commands import fit_bam as command

HAVE_BAM = importlib.util.find_spec("bam") is not None


@pytest.mark.parametrize(
    ("text", "name", "value", "source"),
    [
        ("kt=0.735 N m/A:Feetech datasheet", "kt", 0.735, "Feetech datasheet"),
        ("R=2.5 ohm:measured with a meter", "R", 2.5, "measured with a meter"),
        (
            "error_gain_ratio=1 1:BAM's STS3215 value",
            "error_gain_ratio",
            1.0,
            "BAM's STS3215 value",
        ),
        ("q_offset=2 deg:rig drawing", "q_offset", math.radians(2), "rig drawing"),
        ("command_delay=6 ms:bus timing", "command_delay", 0.006, "bus timing"),
        ("max_velocity=3400 deg/s:x", "max_velocity", math.radians(3400), "x"),
        ("friction_viscous=0.02 N m s/rad:x", "friction_viscous", 0.02, "x"),
        ("armature=1e-4 kg m^2:x", "armature", 1e-4, "x"),
    ],
)
def test_a_fixed_value_is_read_in_its_unit(text, name, value, source):
    parsed_name, fixed = fb.parse_fixed(text)
    assert parsed_name == name
    assert fixed.value == pytest.approx(value)
    assert fixed.source == source


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("kt=0.735:datasheet", "write the value with its unit, 'N m/A'"),
        ("kt=0.735 N m:datasheet", "write the value with its unit"),
        ("q_offset=0.02:drawing", "bare number with no unit"),
        ("q_offset=2 V:drawing", "q_offset"),
        ("kt=0.735 N m/A", "expected name=value unit:source"),
        ("kt=0.735 N m/A:", "expected name=value unit:source"),
        ("nonsense=1 1:x", "does not know this parameter's unit"),
        ("kt=abc N m/A:x", "is not a number"),
        ("kt=nan N m/A:x", "must be finite"),
    ],
)
def test_a_fixed_value_without_its_unit_or_source_is_refused(text, message):
    with pytest.raises(fb.FitBamError, match=message):
        fb.parse_fixed(text)


def raw_log(kp=32, times=(0.0, 0.004, 0.012), positions=(0.0, 0.1, 0.3), enable=(0, 1, 1)):
    return {
        "mass": 0.05,
        "arm_mass": 0.0,
        "length": 0.1,
        "kp": kp,
        "vin": 7.4,
        "entries": [
            {
                "timestamp": t,
                "position": p,
                "goal_position": 0.5,
                "torque_enable": bool(e),
            }
            for t, p, e in zip(times, positions, enable, strict=True)
        ],
    }


def test_resample_interpolates_like_bam_process():
    log = fb.resample(raw_log(), dt_s=0.005)
    assert log["dt"] == 0.005
    assert [e["timestamp"] for e in log["entries"]] == pytest.approx([0.0, 0.005, 0.01])
    # 0.005 s lies a quarter of the way from 0.004 to 0.008... of 0.004 to 0.012.
    assert log["entries"][1]["position"] == pytest.approx(0.1 + 0.2 * (0.001 / 0.008))
    assert [e["torque_enable"] for e in log["entries"]] == [False, True, True]
    assert log["kp"] == 32 and log["vin"] == 7.4


def test_speed_bound_is_the_fastest_goal_move_with_the_torque_on():
    log = {
        "dt": 0.01,
        "entries": [
            {"goal_position": 0.0, "torque_enable": False},
            {"goal_position": 1.0, "torque_enable": False},  # off: does not count
            {"goal_position": 1.02, "torque_enable": True},
            {"goal_position": 1.05, "torque_enable": True},
        ],
    }
    assert fb.speed_bound([log]) == pytest.approx(3.0)


def write_logs(tmp_path, kps):
    for i, kp in enumerate(kps):
        (tmp_path / f"log{i}.json").write_text(json.dumps(raw_log(kp=kp)))


def test_the_highest_kp_is_held_out_by_default(tmp_path):
    write_logs(tmp_path, [8, 16, 32, 32])
    train, held, rule = command._split(command._read_logs([tmp_path]), None)
    assert [log["kp"] for _, log in held] == [32, 32]
    assert [log["kp"] for _, log in train] == [8, 16]
    assert "highest kp, 32" in rule


def test_a_given_kp_is_held_out(tmp_path):
    write_logs(tmp_path, [8, 16, 32])
    train, held, _ = command._split(command._read_logs([tmp_path]), 16)
    assert [log["kp"] for _, log in held] == [16]
    with pytest.raises(fb.FitBamError, match="no log has that kp"):
        command._split(command._read_logs([tmp_path]), 4)


def test_with_one_kp_the_last_log_is_held_out(tmp_path):
    write_logs(tmp_path, [32, 32, 32])
    train, held, rule = command._split(command._read_logs([tmp_path]), None)
    assert [path.rsplit("/", 1)[-1] for path, _ in held] == ["log2.json"]
    assert len(train) == 2 and "last log by file name" in rule


def test_one_log_is_not_enough(tmp_path):
    write_logs(tmp_path, [32])
    with pytest.raises(fb.FitBamError, match="at least two logs"):
        command._split(command._read_logs([tmp_path]), None)


def test_a_file_that_is_not_a_bam_log_is_refused(tmp_path):
    bad = raw_log()
    del bad["arm_mass"]
    (tmp_path / "bad.json").write_text(json.dumps(bad))
    with pytest.raises(fb.FitBamError, match="not a BAM log: no arm_mass"):
        command._read_logs([tmp_path])


@pytest.mark.skipif(HAVE_BAM, reason="BAM is installed here")
def test_without_bam_the_command_says_how_to_get_it(tmp_path, capsys):
    write_logs(tmp_path, [8, 32])
    argv = ["fit-bam", "--json", "--model", "m1", "--actuator", "sts3215", str(tmp_path)]
    assert cli.main(argv) == 2
    result = json.loads(capsys.readouterr().out)
    assert result["verdict"] == "error"
    assert "Python 3.12" in result["summary"] and "--extra bam" in result["summary"]


def test_the_model_must_be_one_of_bams(capsys):
    assert cli.main(["fit-bam", "--model", "m7", "--actuator", "sts3215", "x"]) == 2
    assert "invalid choice: 'm7'" in capsys.readouterr().err
