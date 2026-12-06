"""The export-bam command: run records as BAM raw logs. It only reads and writes files.

It never contacts an actuator. ``servobench.export_bam`` says what is written
and from what. ``kp``, the firmware P gain's raw register value, is given on the
command line until an adapter records it (plan steps 9 and 10); the output says
it was given by the user.

Verdicts: ``pass`` when every run asked for was exported; ``partial`` when some
were and the rest were refused, each with its reason; ``refused`` (exit 2) when
none could be. A file that cannot be written makes it ``error`` (exit 4).
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Any

from servobench import export_bam
from servobench.commands import (
    ERROR,
    PARTIAL,
    PASS,
    REFUSED,
    CommandResult,
    ExitCode,
    error_details,
)

COMMAND = "export-bam"
DEFAULT_OUT = "bam_raw"
# bam.process resamples to 5 ms by default; BAM warns when the logs of a batch
# differ by more than one step, and cuts them all to the shortest.
BAM_DT_S = 0.005


def export(
    run_dirs: Sequence[str | Path], *, kp: int, out_dir: str | Path = DEFAULT_OUT
) -> CommandResult:
    try:
        kp = export_bam.check_kp(kp)
    except ValueError as error:
        return _usage(str(error))
    if not run_dirs:
        return _usage("give at least one run directory to export")
    out = Path(out_dir)

    exported: list[dict[str, Any]] = []
    refused: list[dict[str, str]] = []
    files: dict[str, str] = {}
    for path in export_bam.expand(run_dirs):
        try:
            log = export_bam.bam_log(export_bam.load_for_export(path), kp=kp)
        except export_bam.ExportRefused as reason:
            refused.append({"run_dir": str(path), "reason": str(reason)})
            continue
        try:
            written = export_bam.write_log(log, out)
        except FileExistsError:
            refused.append(
                {
                    "run_dir": str(path),
                    "reason": f"{out / log.name} already exists; it was left as it is. Move it,"
                    " or give another --out",
                }
            )
            continue
        except OSError as error:
            return CommandResult(
                command=COMMAND,
                verdict=ERROR,
                summary=f"Error: {out / log.name} could not be written: {error}.",
                exit_code=ExitCode.DEVICE,
                needs_human=False,
                next="Check that the output directory can be written, then export again.",
                metrics=_metrics(kp, out, exported, refused),
                files=files,
                error=error_details(error),
            )
        entries = log.data["entries"]
        exported.append(
            {
                "run_dir": str(path),
                "file": str(written),
                "entries": len(entries),
                "duration_s": entries[-1]["timestamp"],
                "entry_keys": list(entries[0]),
                "notes": list(log.notes),
            }
        )
        files[str(written)] = f"BAM raw log of {path.name}"

    metrics = _metrics(kp, out, exported, refused)
    if not exported:
        first = refused[0]["reason"] if refused else "nothing to export"
        return CommandResult(
            command=COMMAND,
            verdict=REFUSED,
            summary=f"Refused: no run could be exported. {first}.",
            exit_code=ExitCode.USAGE,
            needs_human=False,
            next="Export completed runs made with a [load]; `servobench runs` lists them.",
            metrics=metrics,
        )
    verdict = PASS if not refused else PARTIAL
    summary = f"Exported {len(exported)} run(s) to {out} as BAM raw logs, with kp {kp} as given."
    if refused:
        summary += f" {len(refused)} refused; see metrics.refused."
    batch = metrics["batch_notes"]
    if batch:
        summary += f" {batch[0]}"
    return CommandResult(
        command=COMMAND,
        verdict=verdict,
        summary=summary,
        exit_code=ExitCode.PASS,
        needs_human=False,
        next=f"With BAM installed (Python 3.12), resample them: python -m bam.process --raw"
        f" {out} --logdir <processed directory>. Give each set of runs made with another kp its"
        " own export.",
        metrics=metrics,
        files=files,
    )


def _metrics(
    kp: int, out: Path, exported: list[dict[str, Any]], refused: list[dict[str, str]]
) -> dict[str, Any]:
    notes: list[str] = []
    if exported:
        durations = [item["duration_s"] for item in exported]
        shortest, longest = min(durations), max(durations)
        if longest - shortest > BAM_DT_S:
            notes.append(
                f"The logs last from {shortest:.3f} s to {longest:.3f} s; BAM fits a batch only"
                f" up to the shortest ({shortest:.3f} s), so fit logs of similar length together."
            )
        keys = {tuple(item["entry_keys"]) for item in exported}
        if len(keys) > 1:
            notes.append(
                "The logs do not all have the same fields; BAM takes the first log's fields for"
                " a whole batch, so do not fit them together."
            )
    return {
        "kp": kp,
        "kp_source": export_bam.KP_GIVEN,
        "out_dir": str(out),
        "exported": exported,
        "refused": refused,
        "batch_notes": notes,
    }


def _usage(problem: str) -> CommandResult:
    return CommandResult(
        command=COMMAND,
        verdict=ERROR,
        summary=f"Error: {problem}.",
        exit_code=ExitCode.USAGE,
        needs_human=False,
        next="Run `servobench export-bam --help` for the arguments.",
    )
