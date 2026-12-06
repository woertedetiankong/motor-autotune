"""The fit-bam command: fit one of BAM's friction models to BAM logs, reading and writing files.

It never contacts an actuator. It reads BAM raw logs (``servobench export-bam``
writes them; BAM's own recorders' logs work too, and logs already resampled by
``bam.process`` are taken as they are), holds some out, fits the rest with
``servobench.analysis.fit_bam``, and writes into its own directory, by default
``bam_fits/<UTC time>-<model>-<actuator>/``:

``fit.json``
    Everything about the fit: the logs and which were held out, each parameter
    with its status, uncertainty and reason, the fixed ones with their sources,
    every start, and the errors on the fitted and held-out logs.
``bam_params.json``
    The parameters file BAM loads (``bam.model.load_model``). Written only when
    every fitted parameter is identifiable.
``holdout_overlay.png``
    The first held-out log: measured position, the model with BAM's initial
    values, and the fitted model.

Which logs are held out: those of ``--holdout-kp``; without it, those of the
highest kp when the logs have more than one, as BAM validates by holding out a
kp; with a single kp, the last log by file name. Never under ``runs/``, whose
directories the cool-down reads as runs of the actuator.

Verdicts: ``pass`` when every fitted parameter is identifiable and the
parameters file was written; ``partial`` (exit 0) when some are not, and no
parameters file is written; ``error`` (exit 2) for a request or logs that
cannot be fitted, or BAM not installed; ``error`` (exit 4) when a file cannot be
written.
"""

from __future__ import annotations

import json
import math
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from servobench import __version__
from servobench.analysis import fit_bam as fb
from servobench.clock import utc_now
from servobench.commands import ERROR, PARTIAL, PASS, CommandResult, ExitCode, error_details

COMMAND = "fit-bam"
DEFAULT_OUT_ROOT = "bam_fits"
FIT_FILE = "fit.json"
PARAMS_FILE = "bam_params.json"
PLOT_FILE = "holdout_overlay.png"
_ENTRY_FIELDS = ("timestamp", "position", "goal_position", "torque_enable")
_HEADER_FIELDS = ("mass", "arm_mass", "length", "kp")


def fit(
    paths: Sequence[str | Path],
    *,
    model: str,
    actuator: str,
    fixes: Sequence[str] = (),
    holdout_kp: int | None = None,
    starts: int = fb.STARTS,
    seed: int = 0,
    out_dir: str | Path | None = None,
) -> CommandResult:
    try:
        fb.require_bam()
    except fb.BamUnavailable as error:
        return _usage(str(error), next_="Run it in the Python 3.12 environment with the bam extra.")
    try:
        fixed = dict(fb.parse_fixed(text) for text in fixes)
        logs = _read_logs(paths)
        train, holdout, holdout_rule = _split(logs, holdout_kp)
    except fb.FitBamError as error:
        return _usage(str(error))

    try:
        result = fb.fit_bam(
            [log for _, log in train],
            [log for _, log in holdout],
            model_name=model,
            actuator=actuator,
            fixed=fixed,
            starts=starts,
            seed=seed,
        )
    except fb.FitBamError as error:
        return _usage(str(error))

    metrics = _metrics(result, train, holdout, holdout_rule, fixed, starts, seed)
    params = result.bam_params()
    files: dict[str, str] = {}
    try:
        out = _out_dir(out_dir, model, actuator)
        (out / FIT_FILE).write_text(
            json.dumps({"tool_version": __version__, **metrics}, indent=1) + "\n",
            encoding="utf-8",
        )
        files[str(out / FIT_FILE)] = "the fit: parameters, uncertainties, reasons, starts, errors"
        if params is not None:
            (out / PARAMS_FILE).write_text(json.dumps(params, indent=1) + "\n", encoding="utf-8")
            files[str(out / PARAMS_FILE)] = "BAM's parameters file (bam.model.load_model)"
        if holdout:
            _plot(out / PLOT_FILE, holdout[0], result, fixed)
            files[str(out / PLOT_FILE)] = "measured, initial and fitted position on a held-out log"
    except OSError as error:
        return CommandResult(
            command=COMMAND,
            verdict=ERROR,
            summary=f"Error: the fit ran, but its files could not be written: {error}.",
            exit_code=ExitCode.DEVICE,
            needs_human=False,
            next="Check that the output directory can be written, then fit again.",
            metrics=metrics,
            files=files,
            error=error_details(error),
        )

    missing = [n for n, e in result.estimates.items() if e.status == fb.NOT_IDENTIFIABLE]
    deg = math.degrees(1.0)
    errors = f"train MAE {result.train_mae_rad * deg:.4f} deg"
    if result.holdout_mae_rad is not None:
        errors += (
            f", held-out MAE {result.holdout_mae_rad * deg:.4f} deg (BAM's initial values"
            f" {result.initial_holdout_mae_rad * deg:.4f} deg)"
        )
    if not missing:
        return CommandResult(
            command=COMMAND,
            verdict=PASS,
            summary=f"Fitted BAM {model} with {actuator}: every fitted parameter is identifiable;"
            f" {errors}.",
            exit_code=ExitCode.PASS,
            needs_human=False,
            metrics=metrics,
            files=files,
            run_dir=str(out),
        )
    return CommandResult(
        command=COMMAND,
        verdict=PARTIAL,
        summary=f"Fitted BAM {model} with {actuator}, but {len(missing)} parameter(s) are not"
        f" identifiable ({', '.join(missing)}), so no BAM parameters file was written; {errors}.",
        exit_code=ExitCode.PASS,
        needs_human=False,
        next="Report the identifiable parameters with their uncertainties and the others with"
        " their reasons. To get a parameters file, the human can fix a parameter from a stated"
        " source (--fix name=value unit:source) or record data that determines it; do not fix"
        " one just to get a file.",
        metrics=metrics,
        files=files,
        run_dir=str(out),
    )


def _read_logs(paths: Sequence[str | Path]) -> list[tuple[str, dict[str, Any]]]:
    files: list[Path] = []
    for path in map(Path, paths):
        if path.is_dir():
            files.extend(sorted(path.glob("*.json")))
        else:
            files.append(path)
    if not files:
        raise fb.FitBamError("no logs given: give BAM log files, or directories of them")
    logs = []
    for path in files:
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as error:
            raise fb.FitBamError(f"{path}: cannot be read as JSON: {error}") from None
        problem = _problem(raw)
        if problem:
            raise fb.FitBamError(f"{path}: not a BAM log: {problem}")
        log = dict(raw) if "dt" in raw else fb.resample(raw)
        log["source_file"] = path.name
        logs.append((str(path), log))
    return logs


def _problem(raw: Any) -> str | None:
    if not isinstance(raw, dict):
        return "not a JSON object"
    missing = [key for key in _HEADER_FIELDS if key not in raw]
    if missing:
        return f"no {', '.join(missing)}"
    entries = raw.get("entries")
    if not isinstance(entries, list) or len(entries) < 2:
        return "fewer than two entries"
    missing = [key for key in _ENTRY_FIELDS if key not in entries[0]]
    if missing:
        return f"its entries have no {', '.join(missing)}"
    return None


def _split(logs, holdout_kp):
    if len(logs) < 2:
        raise fb.FitBamError("at least two logs are needed: some to fit, one to check the fit on")
    kps = sorted({log["kp"] for _, log in logs})
    if holdout_kp is not None:
        if holdout_kp not in kps:
            raise fb.FitBamError(
                f"--holdout-kp {holdout_kp}: no log has that kp; the logs have {kps}"
            )
        rule = f"every log with kp {holdout_kp} (--holdout-kp)"
        held = [item for item in logs if item[1]["kp"] == holdout_kp]
    elif len(kps) > 1:
        rule = f"every log with the highest kp, {kps[-1]}, as BAM validates by holding out a kp"
        held = [item for item in logs if item[1]["kp"] == kps[-1]]
    else:
        last = max(logs, key=lambda item: Path(item[0]).name)
        rule = f"the last log by file name ({Path(last[0]).name}): every log has kp {kps[0]}"
        held = [last]
    held_ids = {id(item) for item in held}
    train = [item for item in logs if id(item) not in held_ids]
    if not train:
        raise fb.FitBamError(f"holding out {rule} leaves nothing to fit")
    return train, held, rule


def _metrics(result, train, holdout, holdout_rule, fixed, starts, seed) -> dict[str, Any]:
    def described(items):
        return [
            {
                "file": path,
                "kp": log["kp"],
                "trajectory": log.get("trajectory"),
                "vin_v": log.get("vin"),
                "tip_mass_kg": log["mass"],
                "arm_mass_kg": log["arm_mass"],
                "length_m": log["length"],
                "duration_s": len(log["entries"]) * log["dt"],
                "servobench_run": log.get("servobench_run"),
                "kp_source": log.get("kp_source"),
            }
            for path, log in items
        ]

    return {
        "model": result.model,
        "actuator": result.actuator,
        "parameters": {name: e.to_dict() for name, e in result.estimates.items()},
        "fixed": {name: {"value": f.value, "source": f.source} for name, f in fixed.items()},
        "all_identifiable": result.all_identifiable,
        "train_mae_rad": result.train_mae_rad,
        "train_rms_rad": result.train_rms_rad,
        "holdout_mae_rad": result.holdout_mae_rad,
        "holdout_rms_rad": result.holdout_rms_rad,
        "initial_holdout_mae_rad": result.initial_holdout_mae_rad,
        "holdout_rule": holdout_rule,
        "train_logs": described(train),
        "holdout_logs": described(holdout),
        "speed_bound_rad_s": result.speed_bound_rad_s,
        "residual_inflation": result.inflation,
        "search": {
            "method": "least squares from several starts (scipy.optimize.least_squares)",
            "starts": starts,
            "seed": seed,
            "max_evaluations_per_start": fb.MAX_EVALUATIONS,
            "resample_dt_s": fb.DT_S,
            "elapsed_s": result.elapsed_s,
            "runs": [
                {
                    "index": s.index,
                    "origin": s.origin,
                    "rms_rad": s.rms_rad,
                    "mae_rad": s.mae_rad,
                    "evaluations": s.evaluations,
                    "same_minimum": s.same_minimum,
                    "values": s.values,
                }
                for s in result.starts
            ],
        },
        "fitted_values": result.best_values,
    }


def _out_dir(out_dir, model, actuator) -> Path:
    if out_dir is not None:
        path = Path(out_dir)
        path.mkdir(parents=True, exist_ok=False)
        return path
    root = Path(DEFAULT_OUT_ROOT)
    name = f"{utc_now().strftime('%Y%m%dT%H%M%SZ')}-{model}-{actuator}"
    path, n = root / name, 1
    while path.exists():
        n += 1
        path = root / f"{name}-{n}"
    path.mkdir(parents=True)
    return path


def _plot(path: Path, item, result, fixed) -> None:
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure

    source, log = item
    parameters = fb.make_model(result.model, result.actuator).get_parameters()
    initial = {n: float(p.value) for n, p in parameters.items()}
    initial.update({n: f.value for n, f in fixed.items()})
    times = [k * log["dt"] for k in range(len(log["entries"]))]
    deg = math.degrees(1.0)
    measured = [e["position"] * deg for e in log["entries"]]
    goal = [e["goal_position"] * deg for e in log["entries"]]
    figure = Figure(figsize=(9, 4.5))
    FigureCanvasAgg(figure)
    axes = figure.add_subplot()
    axes.plot(times, goal, color="0.75", linewidth=1, label="goal")
    axes.plot(times, measured, color="black", linewidth=1.2, label="measured")
    for label, values, style in (
        ("BAM's initial values", initial, ":"),
        ("fitted", result.best_values, "--"),
    ):
        predicted = fb.simulate_positions(
            log, model_name=result.model, actuator=result.actuator, values=values
        )
        error = sum(abs(p * deg - m) for p, m in zip(predicted, measured, strict=True))
        axes.plot(
            times,
            predicted * deg,
            style,
            linewidth=1.2,
            label=f"{label} (MAE {error / len(measured):.3f} deg)",
        )
    axes.set_xlabel("time (s)")
    axes.set_ylabel("position (deg)")
    axes.set_title(
        f"BAM {result.model} with {result.actuator}, held out: {Path(source).name} (kp {log['kp']})"
    )
    axes.legend(fontsize=8)
    figure.tight_layout()
    figure.savefig(path, dpi=110)


def _usage(problem: str, next_: str | None = None) -> CommandResult:
    return CommandResult(
        command=COMMAND,
        verdict=ERROR,
        summary=f"Error: {problem.rstrip('.')}.",
        exit_code=ExitCode.USAGE,
        needs_human=False,
        next=next_ or "Run `servobench fit-bam --help` for the arguments.",
    )
