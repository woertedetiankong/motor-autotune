"""Fitting BAM's friction models to BAM logs (plan step B2).

BAM (Better Actuator Models, https://github.com/Rhoban/bam, Apache-2.0) models a
servo driving a pendulum: an actuator (its firmware's control law and motor) and
one of six friction models, m1 to m6. This module fits such a model's
parameters to logs, with BAM's own model and simulator (``bam.model``,
``bam.actuators``, ``bam.simulate.Simulator.rollout_log`` with the control
recomputed from the simulated state, as BAM's ``fit.py`` does), and says how
well each parameter is known. It imports BAM only when called, so the rest of
servobench works without it; BAM needs Python 3.12 (``BamUnavailable`` says so).

The logs are BAM raw logs (``servobench export-bam`` writes them), resampled
here exactly as ``python -m bam.process`` does (``resample``).

The search. BAM's ``fit.py`` minimises the mean absolute position error with
CMA-ES over 100,000 trials by default. On logs simulated by BAM from known
parameters (plan step B2), CMA-ES with 1500 trials per start ended in false
minima 0.6 to 1.0 deg from the data with kt and R 40 to 98 % off, while least
squares from random starts found the true parameters exactly from half of
them, about 4 s each (the owner chose this search, 2026-12-06). So the fit is
least squares (``scipy.optimize.least_squares``, within BAM's bounds, each
parameter scaled by its bound width) on the position residual at every
resampled step, from ``STARTS`` starts: BAM's initial values, then points drawn
uniformly within the bounds from ``seed``. The best start is kept, and the
mean absolute error BAM scores by is reported beside the RMS.

One bound is taken from the data. The Feetech actuator's ``max_velocity``
limits how fast the firmware moves its internal target; above the fastest the
commands ever ask for, it has no effect at all, and a start there is stuck on a
flat floor. Its upper bound is therefore the fastest goal speed in the fitted
logs while the torque is on (``speed_bound``). A fit that ends at that bound
says only that the limit is at least that fast: it is reported as not
identifiable, with that lower bound.

How well each is known: as servobench's own fit (``servobench.analysis.fit``).
The Jacobian of the residuals at the best fit, by central differences; the
covariance ``s^2 (J^T J)^-1`` with ``s^2`` the residual variance, inflated by
batch means for correlated residuals, and infinite along a direction the
residuals do not see. A parameter is identifiable when its standard uncertainty
is at most ``IDENTIFIABLE_REL_MAX`` (10 %) of its size and the starts that
reached the best minimum agree on it, and it did not end at one of BAM's
bounds other than zero (a value at such a bound is a bound, not a
measurement). Its size is its value, but at least
``SIZE_FLOOR_SHARE`` of its bound width, so a parameter whose true value is zero
(a rig with no offset) can be identifiable too. A parameter given a value with
``Fixed`` is not fitted and is reported with its source.

The parameters file BAM loads (``bam.model.load_model``) is produced only when
every fitted parameter is identifiable: a value the data did not determine is
never written as if it were measured. Fix such a parameter from a stated
source, or record data that determines it.
"""

from __future__ import annotations

import math
import sys
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

import numpy as np
from scipy.optimize import least_squares

from servobench.analysis.fit import IDENTIFIABLE_REL_MAX, _inflation
from servobench.units import Dimension, UnitError, parse

DT_S = 0.005  # bam.process's default resampling step
# On logs simulated by BAM, about half the starts reached the true minimum; with
# 8, all missing it would be a chance of about 0.4 %.
STARTS = 8
MAX_EVALUATIONS = 300  # residual evaluations per start, Jacobian steps not counted
# Starts whose RMS error is within this share of the best reached the same minimum.
SAME_MINIMUM_SHARE = 0.01
SAME_MINIMUM_RAD = 1e-6  # ... or within this, when the best is (nearly) exact
AGREEMENT_SIGMAS = 3.0
AGREEMENT_SHARE = 0.02
SIZE_FLOOR_SHARE = 0.05
AT_BOUND_SHARE = 0.001  # a value this close to a bound (share of the width) is at it
_JACOBIAN_STEP_SHARE = 1e-4  # of the bound width
# A direction of the column-normalised Jacobian whose singular value is below
# this share of the largest is one the residuals do not see: central
# differences are good to about 1e-6, so a smaller value is not a measurement.
# On a small slow sine (tests/bam_support.SmallSine) kt, R and the error gain
# trade off along a direction at 1e-8 of the largest.
NULL_SHARE = 1e-6
SPEED_BOUND = "max_velocity"
MODELS = ("m1", "m2", "m3", "m4", "m5", "m6")

# The unit of each BAM parameter, as BAM's source states it, and the Dimension
# servobench parses a value in when it has one. "1" is a pure number.
UNITS: dict[str, tuple[str, Dimension | None]] = {
    "kt": ("N m/A", None),
    "R": ("ohm", None),
    "armature": ("kg m^2", None),
    "error_gain_ratio": ("1", None),
    "max_velocity": ("rad/s", Dimension.ANGULAR_VELOCITY),
    "q_offset": ("rad", Dimension.ANGLE),
    "command_delay": ("s", Dimension.TIME),
    "friction_base": ("N m", Dimension.TORQUE),
    "friction_stribeck": ("N m", Dimension.TORQUE),
    "friction_viscous": ("N m s/rad", Dimension.ROTATIONAL_DAMPING),
    "load_friction_base": ("1", None),
    "load_friction_stribeck": ("1", None),
    "load_friction_motor": ("1", None),
    "load_friction_external": ("1", None),
    "load_friction_motor_stribeck": ("1", None),
    "load_friction_external_stribeck": ("1", None),
    "load_friction_motor_quad": ("1/(N m)", None),
    "load_friction_external_quad": ("1/(N m)", None),
    "dtheta_stribeck": ("rad/s", Dimension.ANGULAR_VELOCITY),
    "alpha": ("1", None),
}
UNKNOWN_UNIT = "BAM's unit, not stated"

IDENTIFIABLE = "identifiable"
NOT_IDENTIFIABLE = "not_identifiable"
FIXED = "fixed"


class BamUnavailable(Exception):
    """BAM is not installed in this Python."""


class FitBamError(ValueError):
    """The logs or the request cannot be fitted as they are."""


def require_bam() -> Any:
    """Import BAM's model, actuators and simulator, or say how to get them."""
    try:
        from bam import actuators, model, simulate
    except ImportError as error:
        version = ".".join(map(str, sys.version_info[:3]))
        raise BamUnavailable(
            f"BAM (better-actuator-models) is not installed in this Python ({version}):"
            f" {error}. It needs Python 3.12; install servobench's bam extra there, for"
            " example: UV_PROJECT_ENVIRONMENT=.venv-bam uv run --python 3.12 --extra bam"
            " servobench fit-bam LOG..."
        ) from None
    return model, actuators, simulate


@dataclass(frozen=True)
class Fixed:
    """A parameter held at a stated value instead of fitted, and where the value comes from."""

    value: float  # in the parameter's unit (UNITS)
    source: str


def parse_fixed(text: str) -> tuple[str, Fixed]:
    """``"name=value unit:source"``, for example ``"kt=0.735 N m/A:datasheet"``.

    The unit must be written. A parameter with a servobench dimension accepts any
    unit of it (``"q_offset=1 deg:rig drawing"``); the others take exactly the unit
    in ``UNITS`` (``1`` for a pure number).
    """
    name, sep, rest = text.partition("=")
    name = name.strip()
    quantity, sep2, source = rest.partition(":")
    if not sep or not sep2 or not name or not quantity.strip() or not source.strip():
        raise FitBamError(
            f"--fix {text!r}: expected name=value unit:source, for example"
            ' "kt=0.735 N m/A:datasheet"'
        )
    if name not in UNITS:
        raise FitBamError(
            f"--fix {name}: servobench does not know this parameter's unit, so it cannot"
            f" check one; known: {', '.join(sorted(UNITS))}"
        )
    unit, dimension = UNITS[name]
    quantity = quantity.strip()
    if dimension is not None:
        try:
            value = parse(quantity, dimension, field=name)
        except UnitError as error:
            raise FitBamError(f"--fix {error}") from None
    else:
        number, _, written = quantity.partition(" ")
        if _squash(written) != _squash(unit):
            raise FitBamError(
                f"--fix {name}: write the value with its unit, {unit!r}, for example"
                f' "{name}=1.0 {unit}:source"; got {quantity!r}'
            )
        try:
            value = float(number)
        except ValueError:
            raise FitBamError(f"--fix {name}: {number!r} is not a number") from None
    if not math.isfinite(value):
        raise FitBamError(f"--fix {name}: the value must be finite")
    return name, Fixed(value=value, source=source.strip())


def _squash(unit: str) -> str:
    return "".join(ch for ch in unit if ch not in " *·")


def resample(raw: Mapping[str, Any], dt_s: float = DT_S) -> dict[str, Any]:
    """A raw log resampled to ``dt_s``, as ``python -m bam.process`` does it.

    Every entry field is interpolated linearly between the two raw entries
    around each step, ``torque_enable`` is then true where the interpolation is
    above 0.5, and ``dt`` is added to the header.
    """
    entries = raw["entries"]
    if len(entries) < 2:
        raise FitBamError("a log needs at least two entries")
    out = {key: value for key, value in raw.items() if key != "entries"}
    out["dt"] = dt_s
    out["entries"] = []
    duration = entries[-1]["timestamp"]
    frame = 0
    for t in np.arange(0.0, duration, dt_s):
        while t > entries[frame + 1]["timestamp"]:
            frame += 1
        a, b = entries[frame], entries[frame + 1]
        share = (t - a["timestamp"]) / (b["timestamp"] - a["timestamp"])
        new = {key: a[key] + (b[key] - a[key]) * share for key in a if key != "timestamp"}
        new["torque_enable"] = bool(new["torque_enable"] > 0.5)
        new["timestamp"] = float(t)
        out["entries"].append(new)
    return out


def speed_bound(logs: Sequence[Mapping[str, Any]]) -> float:
    """The fastest the goal position moves between two steps while the torque is on, rad/s."""
    fastest = 0.0
    for log in logs:
        goal = np.array([e["goal_position"] for e in log["entries"]], dtype=float)
        on = np.array([bool(e["torque_enable"]) for e in log["entries"]])
        if goal.size > 1:
            both = on[1:] & on[:-1]
            if both.any():
                fastest = max(fastest, float(np.max(np.abs(np.diff(goal))[both])) / log["dt"])
    return fastest


@dataclass
class BamEstimate:
    name: str
    unit: str
    status: str  # IDENTIFIABLE, NOT_IDENTIFIABLE or FIXED
    value: float | None  # None when not identifiable
    uncertainty: float | None  # one standard uncertainty, same unit
    reason: str
    fitted_value: float | None = None  # the best fit's number, even when not identifiable
    bounds: tuple[float, float] | None = None
    lower_bound: float | None = None  # what is known when only a bound is
    source: str | None = None  # for a fixed parameter

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "value": self.value,
            "uncertainty": self.uncertainty,
            "unit": self.unit,
            "reason": self.reason,
            "fitted_value": self.fitted_value,
            "bounds": None if self.bounds is None else list(self.bounds),
            "lower_bound": self.lower_bound,
            "source": self.source,
        }


@dataclass
class BamStart:
    index: int
    origin: str  # "BAM's initial values" or "random"
    rms_rad: float
    mae_rad: float
    values: dict[str, float]
    evaluations: int
    same_minimum: bool = False


@dataclass
class BamFitResult:
    model: str
    actuator: str
    estimates: dict[str, BamEstimate]
    starts: list[BamStart]
    train_logs: int
    holdout_logs: int
    train_mae_rad: float
    train_rms_rad: float
    holdout_mae_rad: float | None
    holdout_rms_rad: float | None
    initial_holdout_mae_rad: float | None  # BAM's initial values (fixed ones applied)
    speed_bound_rad_s: float | None
    inflation: float
    elapsed_s: float
    best_values: dict[str, float] = field(default_factory=dict)  # every parameter, as fitted

    @property
    def all_identifiable(self) -> bool:
        return all(e.status != NOT_IDENTIFIABLE for e in self.estimates.values())

    def bam_params(self) -> dict[str, Any] | None:
        """BAM's parameters file contents, or None when a fitted parameter is not identifiable."""
        if not self.all_identifiable:
            return None
        data: dict[str, Any] = dict(self.best_values)
        data["model"] = self.model
        data["actuator"] = self.actuator
        return data


def make_model(model_name: str, actuator: str, values: Mapping[str, float] | None = None) -> Any:
    bam_model, bam_actuators, _ = require_bam()
    if model_name not in bam_model.models:
        raise FitBamError(f"unknown BAM model {model_name!r}; BAM has {', '.join(MODELS)}")
    if actuator not in bam_actuators.actuators:
        known = ", ".join(sorted(bam_actuators.actuators))
        raise FitBamError(f"unknown BAM actuator {actuator!r}; BAM has {known}")
    model = bam_model.models[model_name]()
    model.set_actuator(bam_actuators.actuators[actuator]())
    model.actuator_name = actuator
    parameters = model.get_parameters()
    for name, value in (values or {}).items():
        parameters[name].value = value
    return model


def batches(logs: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """The logs as BAM batches: one per group of logs with the same fields and length.

    Within a batch every header value and every entry field is an array across
    its logs, as ``bam.logs.Logs.make_batch`` builds it, so one rollout
    simulates them all. Grouping keeps every step of every log, where BAM's
    single batch is cut to its shortest log.
    """
    groups: dict[tuple[Any, ...], list[Mapping[str, Any]]] = {}
    for log in logs:
        key = (tuple(sorted(log["entries"][0])), len(log["entries"]), log["dt"])
        groups.setdefault(key, []).append(log)
    out = []
    for group in groups.values():
        batch: dict[str, Any] = {
            key: np.array([log[key] for log in group]) for key in group[0] if key != "entries"
        }
        fields = list(group[0]["entries"][0])
        batch["entries"] = [
            {key: np.array([log["entries"][k][key] for log in group]) for key in fields}
            for k in range(len(group[0]["entries"]))
        ]
        out.append(batch)
    return out


class _Problem:
    """Residuals of one model and actuator against a set of batches."""

    def __init__(self, model_name, actuator, batches_, fixed, names):
        self.model_name, self.actuator = model_name, actuator
        self.batches = batches_
        self.fixed = {name: f.value for name, f in fixed.items()}
        self.names = names
        _, _, self.simulate = require_bam()
        self.measured = [
            np.array([e["position"] for e in batch["entries"]], dtype=float) for batch in batches_
        ]
        self.sizes = [
            m.shape[0] for m in self.measured for _ in range(m.shape[1] if m.ndim > 1 else 1)
        ]
        self.evaluations = 0

    def values(self, x: np.ndarray) -> dict[str, float]:
        return {**self.fixed, **dict(zip(self.names, map(float, x), strict=True))}

    def residuals(self, x: np.ndarray) -> np.ndarray:
        return self.residuals_of(self.values(x))

    def residuals_of(self, values: Mapping[str, float]) -> np.ndarray:
        self.evaluations += 1
        parts = []
        for batch, measured in zip(self.batches, self.measured, strict=True):
            model = make_model(self.model_name, self.actuator, values)
            simulated, _, _ = self.simulate.Simulator(model).rollout_log(
                batch, simulate_control=True
            )
            error = np.asarray(simulated, dtype=float).reshape(measured.shape) - measured
            parts.append(error.T.ravel() if error.ndim > 1 else error)  # log after log
        return np.concatenate(parts)


def fit_bam(
    train: Sequence[Mapping[str, Any]],
    holdout: Sequence[Mapping[str, Any]],
    *,
    model_name: str,
    actuator: str,
    fixed: Mapping[str, Fixed] | None = None,
    starts: int = STARTS,
    seed: int = 0,
    max_evaluations: int = MAX_EVALUATIONS,
) -> BamFitResult:
    """Fit ``model_name`` with ``actuator`` to resampled ``train`` logs; score it on ``holdout``."""
    began = time.monotonic()
    fixed = dict(fixed or {})
    if not train:
        raise FitBamError("there are no logs to fit")
    if starts < 1:
        raise FitBamError("starts must be 1 or more")
    model = make_model(model_name, actuator)
    parameters = model.get_parameters()
    unknown = sorted(set(fixed) - set(parameters))
    if unknown:
        raise FitBamError(
            f"{', '.join(unknown)}: not a parameter of {model_name} with {actuator};"
            f" its parameters are {', '.join(sorted(parameters))}"
        )
    names = [name for name in parameters if name not in fixed]
    if not names:
        raise FitBamError("every parameter is fixed; there is nothing to fit")
    lower = np.array([parameters[n].min for n in names], dtype=float)
    upper = np.array([parameters[n].max for n in names], dtype=float)
    bound = None
    if SPEED_BOUND in names:
        bound = speed_bound(train)
        i = names.index(SPEED_BOUND)
        if lower[i] < bound < upper[i]:
            upper[i] = bound
        else:
            bound = None
    width = upper - lower

    problem = _Problem(model_name, actuator, batches([dict(log) for log in train]), fixed, names)
    rng = np.random.default_rng(seed)
    initial = np.clip([parameters[n].value for n in names], lower, upper)
    results: list[BamStart] = []
    for index in range(starts):
        x0 = initial if index == 0 else rng.uniform(lower, upper)
        before = problem.evaluations
        solution = least_squares(
            problem.residuals,
            x0,
            bounds=(lower, upper),
            x_scale=width,
            diff_step=1e-3,
            max_nfev=max_evaluations,
        )
        residual = problem.residuals(solution.x)
        results.append(
            BamStart(
                index=index,
                origin="BAM's initial values" if index == 0 else "random",
                rms_rad=float(np.sqrt(np.mean(residual**2))),
                mae_rad=float(np.mean(np.abs(residual))),
                values=dict(zip(names, map(float, solution.x), strict=True)),
                evaluations=problem.evaluations - before,
            )
        )
    best = min(results, key=lambda s: s.rms_rad)
    for start in results:
        start.same_minimum = start.rms_rad <= best.rms_rad * (1 + SAME_MINIMUM_SHARE) + (
            SAME_MINIMUM_RAD
        )
    agreeing = [s for s in results if s.same_minimum]

    x = np.array([best.values[n] for n in names])
    residual = problem.residuals(x)
    jacobian = _jacobian(problem, x, lower, upper, width)
    dof = max(residual.size - len(names), 1)
    inflation = _inflation(residual, problem.sizes)
    covariance, tangled = _covariance(jacobian, float(residual @ residual) / dof, names)
    covariance *= inflation

    estimates: dict[str, BamEstimate] = {}
    for i, name in enumerate(names):
        estimates[name] = _judge(
            name,
            float(x[i]),
            math.sqrt(covariance[i, i]) if math.isfinite(covariance[i, i]) else math.inf,
            [s.values[name] for s in agreeing],
            (float(lower[i]), float(upper[i])),
            bound if name == SPEED_BOUND else None,
            tangled.get(name),
        )
    for name, given in fixed.items():
        estimates[name] = BamEstimate(
            name=name,
            unit=UNITS.get(name, (UNKNOWN_UNIT, None))[0],
            status=FIXED,
            value=given.value,
            uncertainty=None,
            reason=f"held fixed, not fitted: {given.source}",
            source=given.source,
        )
    ordered = {name: estimates[name] for name in parameters}

    best_values = {name: float(parameters[name].value) for name in parameters}
    best_values.update(problem.values(x))
    holdout_mae = holdout_rms = initial_mae = None
    if holdout:
        hold = _Problem(model_name, actuator, batches([dict(log) for log in holdout]), fixed, names)
        fitted = hold.residuals_of(best_values)
        holdout_mae = float(np.mean(np.abs(fitted)))
        holdout_rms = float(np.sqrt(np.mean(fitted**2)))
        start_values = {n: float(parameters[n].value) for n in parameters}
        start_values.update({n: f.value for n, f in fixed.items()})
        initial_mae = float(np.mean(np.abs(hold.residuals_of(start_values))))
    return BamFitResult(
        model=model_name,
        actuator=actuator,
        estimates=ordered,
        starts=results,
        train_logs=len(train),
        holdout_logs=len(holdout),
        train_mae_rad=best.mae_rad,
        train_rms_rad=best.rms_rad,
        holdout_mae_rad=holdout_mae,
        holdout_rms_rad=holdout_rms,
        initial_holdout_mae_rad=initial_mae,
        speed_bound_rad_s=bound,
        inflation=inflation,
        elapsed_s=time.monotonic() - began,
        best_values=best_values,
    )


def simulate_positions(
    log: Mapping[str, Any], *, model_name: str, actuator: str, values: Mapping[str, float]
) -> np.ndarray:
    """The positions BAM's model with ``values`` predicts for one resampled log, rad."""
    _, _, simulate = require_bam()
    model = make_model(model_name, actuator, values)
    positions, _, _ = simulate.Simulator(model).rollout_log(dict(log), simulate_control=True)
    return np.asarray(positions, dtype=float)


def _jacobian(problem, x, lower, upper, width) -> np.ndarray:
    columns = []
    for i in range(x.size):
        h = _JACOBIAN_STEP_SHARE * width[i]
        up, down = x.copy(), x.copy()
        up[i] = min(x[i] + h, upper[i])
        down[i] = max(x[i] - h, lower[i])
        columns.append((problem.residuals(up) - problem.residuals(down)) / (up[i] - down[i]))
    return np.column_stack(columns)


def _covariance(
    jacobian: np.ndarray, variance: float, names: Sequence[str]
) -> tuple[np.ndarray, dict[str, list[str]]]:
    """``variance (J^T J)^-1``, infinite along directions J does not see, and who is in them.

    Like ``servobench.analysis.fit._covariance``, but on the Jacobian with each
    column scaled to unit length, because BAM's parameters differ in size by
    orders of magnitude, and with the floor ``NULL_SHARE``. For each parameter
    in an unseen direction, the others in it: a parameter alone in one does
    not change the readings at all; one with others can be traded against them
    without changing a reading.
    """
    n = jacobian.shape[1]
    scale = np.linalg.norm(jacobian, axis=0)
    scale[scale == 0] = 1.0
    _, singular, vt = np.linalg.svd(jacobian / scale, full_matrices=False)
    floor = NULL_SHARE * (singular[0] if singular.size and singular[0] > 0 else 1.0)
    covariance = np.zeros((n, n))
    unseen_rows = [vt[k] for k in range(singular.size) if singular[k] <= floor]
    for k, value in enumerate(singular):
        if value > floor:
            covariance += np.outer(vt[k], vt[k]) * (variance / (value * value))
    covariance /= np.outer(scale, scale)
    if singular.size < n:  # more parameters than residuals
        raise FitBamError("there are fewer readings than parameters to fit")
    tangled: dict[str, list[str]] = {}
    unseen = np.zeros(n, dtype=bool)
    for direction in unseen_rows:
        members = np.abs(direction) > 1e-3
        unseen |= members
        named = [name for name, member in zip(names, members, strict=True) if member]
        for name in named:
            others = tangled.setdefault(name, [])
            others.extend(m for m in named if m != name and m not in others)
    covariance[unseen, :] = math.inf
    covariance[:, unseen] = math.inf
    return covariance, tangled


def _judge(name, value, sigma, agreeing_values, bounds, speed_limit, tangled=None) -> BamEstimate:
    unit = UNITS.get(name, (UNKNOWN_UNIT, None))[0]
    low, high = bounds
    width = high - low
    base = BamEstimate(
        name=name,
        unit=unit,
        status=NOT_IDENTIFIABLE,
        value=None,
        uncertainty=sigma if math.isfinite(sigma) else None,
        reason="",
        fitted_value=value,
        bounds=bounds,
    )
    if speed_limit is not None and value >= speed_limit - AT_BOUND_SHARE * width:
        base.lower_bound = speed_limit
        base.reason = (
            f"the commands never moved faster than {speed_limit:.4g} rad/s while the torque was"
            " on, so the data shows only that the limit is at least that; record faster"
            " commands, or fix it from a stated source"
        )
        return base
    if not math.isfinite(sigma):
        if tangled:
            base.reason = (
                f"the data determine it only together with {', '.join(tangled)}: changing"
                " them together in one proportion leaves every reading the same; fix one"
                " of them from a stated source, or record data that separates them"
            )
        else:
            base.reason = "the readings do not change at all when it changes"
        return base
    size = max(abs(value), SIZE_FLOOR_SHARE * width)
    relative = sigma / size
    if relative > IDENTIFIABLE_REL_MAX:
        base.reason = (
            f"it is determined only to +/- {relative:.0%} of its size (one standard"
            f" uncertainty), more than the {IDENTIFIABLE_REL_MAX:.0%} needed to report it"
        )
        return base
    spread = max(agreeing_values) - min(agreeing_values)
    allowed = max(AGREEMENT_SIGMAS * sigma, AGREEMENT_SHARE * size)
    if len(agreeing_values) > 1 and spread > allowed:
        base.reason = (
            f"the {len(agreeing_values)} starts that reached the same fit error ended"
            f" {spread / size:.0%} of its size apart, more than its uncertainty allows"
        )
        return base
    edge = low if value - low <= high - value else high
    if abs(value - edge) <= AT_BOUND_SHARE * width and edge != 0:
        base.reason = (
            f"the fit ended at BAM's bound for it ({edge:.4g} {unit}), so the data may want a"
            " value beyond it; the number is a bound, not a measurement"
        )
        return base
    note = (
        "; it is at zero, its lower bound, which the data allows"
        if abs(value - edge) <= AT_BOUND_SHARE * width
        else ""
    )
    agree = (
        f"; the {len(agreeing_values)} starts that reached the best fit agree on it"
        if len(agreeing_values) > 1
        else "; only one start reached the best fit"
    )
    base.status = IDENTIFIABLE
    base.value = value
    if abs(value) >= SIZE_FLOOR_SHARE * width:
        size_text = f"+/- {relative:.1%} of its value"
    else:
        size_text = (
            f"+/- {sigma:.3g} {unit}, {relative:.1%} of {SIZE_FLOOR_SHARE:.0%} of BAM's range"
            f" for it ({low:.4g} to {high:.4g} {unit}): it is close to zero"
        )
    base.reason = f"determined to {size_text} (one standard uncertainty){agree}{note}"
    return base
