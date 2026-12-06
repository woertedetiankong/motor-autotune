"""Run records as BAM raw logs (plan step B1).

BAM (Better Actuator Models, https://github.com/Rhoban/bam, Apache-2.0) fits
friction models to logs of a servo driving a pendulum. Its recorders write one
JSON file per run, which ``python -m bam.process`` resamples to a fixed time
step and ``bam.logs.Logs`` loads. This module writes that raw file from a
servobench run record. It does not import BAM: the format below was read from
BAM's source at commit 279c482 (``bam/feetech/record.py``, ``bam/process.py``,
``bam/logs.py``, ``bam/testbench.py``, ``bam/simulate.py``, ``bam/actuator.py``),
and ``tests/test_bam_compat.py`` checks it against BAM itself when BAM is
installed.

The header, in BAM's units (SI):

``mass``
    The point mass at the tip, kg (``[load] tip_mass``).
``arm_mass``
    The arm, a uniform rod from the shaft axis to the tip, kg (``[load] arm_mass``).
``length``
    From the shaft axis to the tip, m (``[load] length``).
``kp``
    The servo firmware's position P gain as its raw register value, the number
    BAM's actuator models multiply the position error by. servobench never
    makes it up: it is given by the person running the export (``kp_source``
    says so), because no adapter records the register yet (plan steps 9 and 10).
``vin``
    The supply voltage, V: the median of the voltage readings while the
    actuator was enabled. BAM's voltage-controlled models drive the motor with it.
``motor``
    The device model as the adapter reports it. BAM does not read it; its fit
    takes the actuator from the command line.
``trajectory``
    ``servobench-<kind>`` (``servobench-step``...), the experiment's kind.

Each entry, one per sample of the real run (the rehearsal is not exported):

``timestamp``
    s since the first exported sample, on the adapter's clock.
``position``
    rad, from the record as read. servobench and BAM both put zero where the
    arm hangs straight down, and both count positive the same way; ``check``'s
    zero item is what confirms that a real rig matches.
``speed``, ``input_volts``, ``temp``
    rad/s, V and degC, written only when every exported sample has the signal
    (BAM only seeds its starting velocity from ``speed``). ``load``, the
    Feetech load register, is never written: servobench has no reading with
    a stated scaling for it, and BAM's fit does not use it.
``goal_position``
    rad: the latest position command sent at or before the sample; before the
    first command, the position that enable held. BAM uses it only while the
    torque is enabled.
``torque_enable``
    True from the moment enable was called until the safe state was confirmed.

Extra header keys, which BAM carries along without reading:
``servobench_run`` (the run directory's name), ``servobench_version``,
``kp_source`` and ``simulated``.

Only a completed run is exported. BAM cuts every log in a batch to the
shortest one, so a run stopped early would shorten the whole batch, and the
data after the stop is not there to fit.
"""

from __future__ import annotations

import json
import statistics
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from servobench import __version__
from servobench.contract import CURRENT, POSITION, TEMPERATURE, VELOCITY, VOLTAGE
from servobench.experiments.runner import Outcome
from servobench.records import RUN_FILE, RecordError, RunRecord, load_run

KP_GIVEN = "given by the user"
TRAJECTORY_PREFIX = "servobench-"
SUFFIX = ".json"

# Optional entry fields: BAM's name, the servobench signal, its unit.
_OPTIONAL_SIGNALS = (
    ("speed", VELOCITY, "rad/s"),
    ("input_volts", VOLTAGE, "V"),
    ("temp", TEMPERATURE, "degC"),
)


class ExportRefused(Exception):
    """A run record that cannot be turned into a BAM log without a guess."""


@dataclass(frozen=True)
class BamLog:
    """One BAM raw log, made from one run record."""

    source: Path  # the run directory
    data: dict[str, Any]  # the JSON object BAM reads
    notes: tuple[str, ...] = field(default=())  # what was left out, and why

    @property
    def name(self) -> str:
        return self.source.name + SUFFIX


def check_kp(kp: object) -> int:
    """``kp`` as BAM wants it: a whole number of zero or more, the raw register value."""
    if isinstance(kp, bool) or not isinstance(kp, int) or kp < 0:
        raise ValueError(
            f"kp must be the firmware P gain's raw register value, a whole number of zero or"
            f" more; got {kp!r}"
        )
    return kp


def bam_log(record: RunRecord, *, kp: int, kp_source: str = KP_GIVEN) -> BamLog:
    """``record`` as a BAM raw log. Raises ``ExportRefused`` saying why it cannot be."""
    kp = check_kp(kp)
    name = record.path.name
    info = record.info
    if record.outcome is None or record.spec is None:
        raise ExportRefused(f"{name} ran no experiment of its own; export its experiments")
    if record.outcome is not Outcome.COMPLETED:
        raise ExportRefused(
            f"{name} did not complete (outcome {record.outcome.value}); BAM cuts every log in"
            " a batch to the shortest, so only completed runs are exported"
        )
    trace = record.trace
    if trace is None or trace.t_enable_s is None or not trace.samples:
        raise ExportRefused(f"{name} has no samples from an enabled actuator")

    bench = info.get("bench") or {}
    if "load" not in bench:
        raise ExportRefused(
            f"{name} was written before run records kept the load (2026-12-06); BAM needs the"
            " tip mass, arm mass and length the run was made with, and they cannot be"
            " recovered from it"
        )
    load = bench["load"]
    if load is None:
        raise ExportRefused(f"{name} was run with no [load]; BAM fits a pendulum and needs one")

    notes: list[str] = []
    samples = [sample for sample in trace.samples if POSITION in sample.values]
    if len(samples) < len(trace.samples):
        notes.append(f"{len(trace.samples) - len(samples)} samples without a position left out")
    if len(samples) < 2:
        raise ExportRefused(f"{name} has fewer than two samples with a position")

    safe = record.safe_state
    t_safe_s = None if safe is None else safe.t_s

    def enabled(t_s: float) -> bool:
        return t_s >= trace.t_enable_s and (t_safe_s is None or t_s < t_safe_s)

    voltages = [s.values[VOLTAGE] for s in samples if VOLTAGE in s.values and enabled(s.t_s)]
    if not voltages:
        raise ExportRefused(
            f"{name} has no supply voltage readings while enabled; BAM's models drive the motor"
            " with the supply voltage (vin), and it is not guessed"
        )

    optional = []
    for key, signal, unit in _OPTIONAL_SIGNALS:
        if all(signal in sample.values for sample in samples):
            optional.append((key, signal))
        else:
            notes.append(f"{key} ({unit}) left out: not every sample has {signal}")
    if any(CURRENT in sample.values for sample in samples):
        notes.append(
            f"{CURRENT} not written: BAM's load field is the Feetech load register, not a current"
        )

    commands = sorted(
        (command for command in trace.commands if command.name == POSITION),
        key=lambda command: command.t_s,
    )
    t0_s = samples[0].t_s
    entries = []
    goal_rad = trace.enable_position_rad
    index = 0
    for sample in samples:
        while index < len(commands) and commands[index].t_s <= sample.t_s:
            goal_rad = commands[index].value
            index += 1
        position_rad = sample.values[POSITION]
        entry: dict[str, Any] = {
            "timestamp": sample.t_s - t0_s,
            "position": position_rad,
        }
        for key, signal in optional:
            entry[key] = sample.values[signal]
        entry["goal_position"] = position_rad if goal_rad is None else goal_rad
        entry["torque_enable"] = enabled(sample.t_s)
        entries.append(entry)

    identity = (info.get("description") or {}).get("identity") or {}
    data: dict[str, Any] = {
        "mass": load["tip_mass_kg"],
        "arm_mass": load["arm_mass_kg"],
        "length": load["length_m"],
        "kp": kp,
        "vin": statistics.median(voltages),
        "motor": identity.get("model"),
        "trajectory": TRAJECTORY_PREFIX + record.spec.kind,
        "servobench_run": name,
        "servobench_version": __version__,
        "kp_source": kp_source,
        "simulated": bool(identity.get("simulated")),
        "entries": entries,
    }
    return BamLog(source=record.path, data=data, notes=tuple(notes))


def expand(paths: Iterable[str | Path]) -> list[Path]:
    """The run directories to export: each path, or a command record's parts in its place.

    A command made of several runs (``characterize``) writes a record of its
    own that lists its runs' directories as ``parts``; giving that record
    exports its parts.
    """
    found: list[Path] = []
    for path in map(Path, paths):
        try:
            info = json.loads((path / RUN_FILE).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            found.append(path)  # load_run reports what is wrong with it
            continue
        parts = info.get("parts") if isinstance(info, dict) else None
        if not parts:
            found.append(path)
            continue
        for part in map(Path, parts):
            if not part.is_dir() and (path.parent / part.name).is_dir():
                part = path.parent / part.name  # recorded relative to another directory
            found.append(part)
    return found


def load_for_export(path: Path) -> RunRecord:
    """``load_run``, with a missing or unreadable record turned into ``ExportRefused``."""
    try:
        return load_run(path)
    except RecordError as error:
        raise ExportRefused(str(error)) from None
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise ExportRefused(f"{path}: the record cannot be read: {error!r}") from None


def write_log(log: BamLog, out_dir: Path) -> Path:
    """Write ``log`` into ``out_dir`` under its run's name; an existing file is left alone."""
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / log.name
    with open(path, "x", encoding="utf-8") as file:
        json.dump(log.data, file, indent=1)
        file.write("\n")
    return path
