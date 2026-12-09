# Development plan

This is the working document for the Claude Code session that builds the tool. It is written so that a session with no knowledge of the earlier discussion can pick it up and continue.

## How to use this document

1. Read `docs/PRD.md` (what is being built and why) and `docs/targets.md` (facts about the hardware, with how sure each one is). `docs/background.md` is optional context.
2. Find the first unticked step in the progress list below and work on that step only.
3. Each step has four parts: **Goal**, **Build**, **Done when**, and **Stop and ask**. A step is finished when every "Done when" check passes and you have shown the evidence, usually the command output.
4. When a step is finished: tick it in the progress list, add a dated line under "Notes for the next session" if there is something the next session must know, commit, and report to the owner.
5. Do not start the next step in the same breath if the step you finished needs the owner's input or review. Otherwise continue.

Steps 1 to 8, B1, B2 and R1 need no hardware. Step 9 needs a document from the owner. Steps 10 to 14 need hardware on the bench and the owner present.

### What to report at the end of each step

- What was built, in a few lines.
- The evidence that the "Done when" checks pass.
- Anything that is unverified, skipped or weaker than planned, stated plainly.
- What is needed from the owner before the next step, if anything.

## Progress

- [x] 1. Project skeleton
- [x] 2. Units and bench limits
- [x] 3. Adapter contract, clocks and the simulated servo
- [x] 4. Experiment runner and safety monitor
- [x] 5. Run records and plots
- [x] 6. Analysis: step response and frequency response
- [x] 7. Command line and `check`, on the simulated servo
- [x] 8. Model fit, `characterize` and simulator export, on the simulated servo
- [x] B1. `export-bam` and the load fields BAM needs, on the simulated servo (no hardware; see "Steps for BAM" below)
- [x] B2. BAM fit, `servobench fit-bam`, on simulated data (no hardware)
- [x] 9. Feetech protocol layer (provisional HLS register table, rule 8)
- [ ] R1. `servobench replay`: a saved model scored on another run, on the simulated servo (no hardware; added 2026-12-07 for step 12's comparison across loads)
- [ ] 10. HD1910 adapter, read-only, on the bench (needs hardware and the owner)
- [ ] 11. First motion and conformance on the bench
- [ ] 12. `characterize` on the real servo: the first public result
- [ ] 13. `tune`
- [ ] 14. `check` across the Microduck's 15 servos, read-only
- [ ] L1. Read-only sim-versus-real diagnosis of a running policy (later; not started)
- [ ] 15. Release preparation

Added 2026-12-06 for the BAM direction (`docs/PRD.md` section 14). The owner placed B1 and B2 before step 9. B3's place (after step 11) is proposed, not yet confirmed.

- [ ] B3. BAM acquisition set on the bench (after step 11, with the owner)

## Rules for every step

Each rule has a reason. If a situation comes up that the rule does not cover, act on the reason.

1. **Real hardware moves only with the owner present and their go-ahead in the current session.** A motor has no undo, and the owner's hand on the power is the last safety layer. A go-ahead given in an earlier session does not carry over.
2. **No persistent write to a device without the owner confirming that specific write.** This covers servo IDs, baud rate, offsets, limits, gains stored in non-volatile memory, and any firmware. A wrong persistent write can leave a servo unreachable or unsafe after power-up.
3. **Do not edit the bench limits file, and do not loosen a limit check to make something pass.** The limits file belongs to the owner. If a limit blocks an experiment, report what was blocked and why.
4. **The tool has no way to clear a device fault.** Recovery from a fault is a human decision. Do not add such a command, even as a convenience.
5. **Every quantity carries an explicit unit.** In the workshop that motivated this project, an agent sent degrees to a tool expecting radians and the robot turned about 60 times too far. A bare number at any boundary is an error.
6. **Nothing is copied from the Microduck rebuild repository** (`kissqy/Microduck-kissqy`). Its original parts are licensed for personal non-commercial use only, and this project will be released under a permissive licence. Take the Feetech protocol from Feetech's own documents. The owner decided on 2026-12-06 that this holds for the whole repository, its `firmware/` folder (stated there as Apache-2.0) included: register addresses its driver uses may be compared with ours as a cross-check, but no code, table or file is copied.
7. **Stay inside the scope.** No MCP server, no graphical interface, no agent harness, no FOC work in this stage. If a step seems to need one of these, stop and ask.
8. **Facts about hardware come from `docs/targets.md` or a primary source, not from memory.** Several HD1910 facts are still unknown and retailer listings disagree. If you need an unknown fact, stop and ask; when a fact is confirmed, record it in `docs/targets.md` with its source.

   **Provisional register source for the HD1910, agreed by the owner on 2026-12-06,** until Feetech's own memory table for the HD-1910-C001 arrives (the owner is asking Feetech or the seller). Feetech has published no HD1910 table; its HLS servo memory table ("磁编码HLS舵机-内存表解析", doc.feetech.cn) is used instead, under these conditions:
   - Use the table from Feetech's own site, checked against it; a copy kept elsewhere is only a pointer.
   - Every register taken from it is recorded in `docs/targets.md` as "HLS table, not confirmed on HD1910" until a read-only readback on the owner's own servo (step 10) confirms it: a value that makes sense (the firmware version matches, the voltage matches the supply, the position follows the horn turned by hand).
   - Nothing is written to a register until it is confirmed that way, and then only to volatile memory (RAM). Persistent writes still need rule 2.
   - What the HLS table and the readbacks do not settle stays "unknown": the control law of operating mode 4 (the factory default, which the HLS table does not list) and its P/D scaling, the behaviour on lost communication, and any register whose meaning differs. Work that depends on these (`tune`, an HD1910 actuator class for BAM) waits for Feetech's table.
   - When Feetech's table arrives, it replaces the HLS table and every provisional row is checked against it.
   - Where it was read (2026-12-06): Feetech's own wiki, <https://ftservo.github.io/ftservo-wiki/>, which <https://www.feetech.cn/> links to, at commit `5637b79`. doc.feetech.cn could not be reached over HTTPS from the development machine, so the two were not compared. The wiki lists the HD-1910-C001's own memory table as still to be supplied.
9. **Fix causes, not symptoms.** Do not special-case a test, widen a tolerance, or mark a test as skipped to get a pass. If a "Done when" check cannot be met after a real attempt, say so and show what you found.
10. **Keep dependencies few.** The runtime needs `numpy`, `scipy`, `matplotlib` and `pyserial`. Add another only with a stated reason. Agreed 2026-12-06: an optional extra, `servobench[bam]`, may add `better-actuator-models` (core package only, not its `identification` extra); the core tool must keep working without it. (`optuna` and `cmaes` were agreed too, then dropped the same day when B2 chose least squares.)
11. **Nothing leaves this machine without the owner's agreement.** That covers creating a public repository, pushing, and publishing a package.

## Architecture

### Parts

```
src/servobench/
  units.py            parse and format quantities; SI units inside
  limits.py           the bench file: load, validate, fingerprint
  contract.py         the adapter interface and its data types
  clock.py            real clock and virtual clock
  model.py            the servo model shared by the simulator and the fit
  adapters/
    sim.py            simulated servo, with fault injection
    feetech.py        Feetech serial protocol            (step 9)
    hd1910.py         HD1910 register map and adapter    (steps 9 to 11)
  experiments/
    spec.py           experiment definitions: hold, step, stepped sine
    runner.py         rehearsal, thermal budget, abort, safe state on every exit
    monitor.py        the safety monitor's checks (no device calls)
  analysis/
    step.py           step-response metrics
    frequency.py      gain and phase from stepped sine
    fit.py            model fit and identifiability
  records.py          run directories
  plots.py
  export.py           parameters for a simulator
  commands/           check, runs, characterize, tune
  cli.py              thin layer over the library
tests/
  conformance/        tests that every adapter must pass
```

`servobench` is a working name. Keep it in as few places as possible (the package directory and `pyproject.toml`) so a rename is cheap.

### How a command runs

1. Load the bench file: which actuator, how to reach it, the limits, the load.
2. Ask the adapter what the actuator can do.
3. Build the experiment and check it against the limits.
4. Rehearse the experiment on the simulated servo. Stop if the rehearsal leaves the limits.
5. Run it on the target while the safety monitor checks every sample.
6. Put the actuator in its safe state, whatever happened.
7. Analyse, write the run record, print the verdict.

### The adapter contract

An adapter is the only code that knows a particular actuator. Keep the interface narrow, because users and their coding agents will write adapters, and because the layer may later be rewritten in a faster language behind the same interface.

It must provide, in whatever exact shape you design in step 3:

- **Describe.** Identity, the signals it can read with their units, the fastest reliable sampling rate, what it can be commanded to do, which parameters can be read and written and whether a write is volatile or persistent, and which protections the hardware really has (limits on the device, a safe state on lost communication, fault latching, on-board capture, on-board test signals).
- **Read** a set of signals, returning values in SI units with a timestamp from the adapter's clock.
- **Command** a setpoint.
- **Enable, disable, and enter the safe state.** The safe state is defined per target. For a bench servo it is torque off.
- **Read faults.** There is no clear-faults call.
- **A clock.** The simulated servo runs on virtual time so tests are fast and repeatable; real adapters use a monotonic clock. The runner waits through the adapter's clock and never calls `sleep` directly.

### The bench file

A small file the owner writes and owns, named `bench.toml`, in the directory where the tool is run. It holds the target (adapter, port, ID), the limits (travel range, speed, current or load, temperature, voltage range, longest experiment, cool-down), and the load on the actuator (for the bench rig, arm mass and length). Values are written with units, for example `"45 deg"`.

The tool reads this file and never writes it, except that `servobench init` creates a commented template and refuses to overwrite an existing file. Every run record stores a fingerprint of the file, and `check` prints the limits in force.

Be honest in the documentation about what this achieves: an agent with a shell can edit the file. The fingerprint makes a change visible; it does not prevent one. Real enforcement is the servo's own protections and the bench power supply's current limit.

### Output

Every command prints a verdict first. With `--json` it prints one JSON object:

```json
{
  "verdict": "pass | partial | fail | refused | aborted | error | safe_state_not_confirmed",
  "summary": "one sentence",
  "exit_code": 0,
  "needs_human": false,
  "next": "what to do about it, when there is something to do",
  "command": "check",
  "metrics": {},
  "files": {},
  "run_dir": "runs/..."
}
```

Exit codes: 0 pass; 1 the measurement ran and the verdict is fail; 2 usage or bench-file error; 3 safety abort; 4 device or communication error. Step 7 settled the verdicts (`partial` for a run in which nothing failed but something was not measured; `refused` when the actuator was never enabled; `safe_state_not_confirmed` on its own) and which outcome takes which code: see `servobench.commands` and `docs/agent-usage.md`.

Every run writes a directory under `runs/` holding the run description, the samples, the metrics and a plot, all as plain files.

## Steps

### Step 1. Project skeleton

**Goal.** A repository that builds, lints and tests, with nothing in it yet.

**Build.**
- Ask the owner to confirm the name and the licence (Apache-2.0 is the default) before creating files that carry them.
- `git init`. Add a `.gitignore` that covers Python artefacts, `.DS_Store`, and `runs/`.
- A `uv` project with a `src/` layout, Python 3.11 or newer, the runtime dependencies from rule 10, and `pytest` and `ruff` as development dependencies.
- A console entry point `servobench` that prints its version.
- A licence file and a three-line `README.md` saying what the project is and that it is not usable yet.

**Done when.**
- `uv run servobench --version` prints a version.
- `uv run pytest` runs and passes with at least one trivial test.
- `uv run ruff check` is clean.
- The first commit exists.

**Stop and ask.** If the owner has not confirmed the name and licence.

### Step 2. Units and bench limits

**Goal.** No number enters the tool without a unit, and the limits are loaded and checked in one place.

**Build.**
- `units.py`: parse strings such as `"45 deg"`, `"0.5 rad"`, `"2 Hz"`, `"300 ms"`, `"6 V"`, `"0.8 A"`, `"60 degC"` into SI values tagged with their dimension. Reject bare numbers, unknown units, and a unit of the wrong dimension for the field. Inside the library, values are SI floats and names carry the unit, for example `position_rad`.
- `limits.py`: load and validate `bench.toml`, produce clear errors that name the field and what was expected, and compute the fingerprint.
- `servobench init`: write the commented template; refuse to overwrite.

**Done when.**
- Tests cover: degrees and radians both accepted for an angle and converted correctly; a bare number rejected; a voltage given where an angle is expected rejected; a missing required limit rejected with a message naming it.
- Changing any limit changes the fingerprint.
- `servobench init` run twice leaves the first file untouched and exits with code 2 the second time.

### Step 3. Adapter contract, clocks and the simulated servo

**Goal.** A simulated servo that behaves enough like a real one to develop and test everything else against, and a contract that the real adapter will also satisfy.

**Build.**
- `contract.py` and `clock.py` as described under Architecture.
- `model.py`: a position servo driving a pendulum load. The internal controller is proportional-derivative with a torque limit and a command delay. The mechanics have the servo's own inertia, viscous and Coulomb friction, and the load's inertia and gravity torque. The load comes from the bench file; the servo's parameters are the model's unknowns.
- `adapters/sim.py`: the model behind the adapter contract, with position quantised to 4096 steps per turn, sampling at a configurable bus rate with timing jitter, measurement noise, a first-order temperature model that heats with effort, and supply voltage.
- Fault injection, selectable from the bench file: reversed direction, wrong zero, overheating, dropped replies, a stuck position reading, and a runaway that ignores commands.
- `tests/conformance/`: tests any adapter must pass. Examples: describe is complete and self-consistent; every signal it claims can be read and has the claimed unit; timestamps increase; the safe state can be entered from any state and reading still works afterwards; a small commanded move changes position in the commanded direction.

**Done when.**
- The conformance suite passes on the simulated servo.
- A simulated step response shows the expected qualitative behaviour, checked by tests: higher proportional gain gives more overshoot, torque limit caps acceleration, the temperature rises under sustained effort and falls at rest.
- A simulated ten-second experiment completes in well under a second of real time.
- Each injected fault is observable through the contract.

### Step 4. Experiment runner and safety monitor

**Goal.** Experiments run the same way every time, and nothing the tool does can leave the limits without being stopped.

**Build.**
- `experiments/spec.py`: `hold`, `step` (one or more amplitudes around a centre), and `stepped_sine` (a list of frequencies at a given amplitude). Each spec validates itself against the limits before anything runs, for example that the commanded positions stay inside the travel range with margin.
- `experiments/runner.py`:
  - **Rehearsal.** Run the spec on the simulated servo first. If the rehearsal leaves the limits, refuse the real run and say which limit and when. There is no flag to skip this.
  - **Safety monitor.** On every sample check position, speed, current or load, temperature and voltage against the limits; count consecutive missing replies; enforce the longest allowed duration. On any violation, enter the safe state, record the reason, and end with a safety abort.
  - **Always leave safely.** The safe state is entered on normal completion, on a violation, on an exception anywhere in the run, and on Ctrl-C.
  - **Thermal budget.** Refuse to start above a starting temperature; after a run, wait for the cool-down before the next one.

**Done when.** Tests show, using fault injection:
- an overheating servo is stopped at the temperature limit and the result is a safety abort;
- a runaway is stopped at the travel or speed limit;
- dropped replies beyond the allowed count stop the run;
- an exception raised in the middle of a run still ends in the safe state;
- a spec whose commanded range exceeds the travel limit is refused before any command is sent;
- a spec that passes its own validation but fails in rehearsal is refused before the real target is touched;
- a second run started while the servo is too warm waits or refuses, as configured.

**Stop and ask.** If you find a path by which a command could reach the target without passing rehearsal and the monitor. That is a design problem to raise, not to patch around.

### Step 5. Run records and plots

**Goal.** Every run leaves a complete, readable record in the user's repository.

**Build.**
- `records.py`: a directory per run under `runs/`, named by time, command and target. It holds the experiment spec, the bench-file fingerprint, the tool version, the adapter's description, the samples as CSV with units in the column names, the verdict and metrics, and the reason for any abort.
- `plots.py`: commanded and measured position against time, with temperature. Saved as PNG.

**Done when.**
- A completed run and an aborted run each produce a record that can be loaded back and that contains everything listed above.
- The record of an aborted run includes the samples up to the abort and the reason.
- A plot file exists for each and opens as a valid image.

### Step 6. Analysis: step response and frequency response

**Goal.** Turn samples into numbers an engineer or an agent can act on, and be right about them.

**Build.**
- `analysis/step.py`: delay, rise time, overshoot, settling time and steady-state error for each step. Work from the timestamps actually recorded; do not assume even spacing.
- `analysis/frequency.py`: for each stepped-sine frequency, discard the start-up transient and fit a sine to command and response by least squares, giving gain and phase.
- Report the sampling rate and jitter actually achieved. Refuse to report a frequency point with too few samples per cycle, and say so, instead of returning a weak number.

**Done when.**
- On simulated data without noise, where the true answer can be computed from the model, overshoot is within 1 percentage point, delay within one sample period, and rise and settling time within 5%.
- With the simulator's noise and timing jitter switched on, the same metrics stay within twice those tolerances.
- Gain and phase from a stepped sine match the model's own frequency response within 1 dB and 5 degrees at frequencies with enough samples per cycle.
- A frequency too high for the sampling rate is reported as not measurable.

If a tolerance here turns out to be unrealistic, report what you measured and propose a new one with the reason. Do not change it silently.

Amended 2026-11-16 after step 6 was built and reviewed:
- **Settling time** is within the larger of 5% (10% with noise and jitter) and the uncertainty the analysis itself reports. Measured worst case was 5.6% and 11.4% on an overdamped servo; with an unquantised reading the error was 0.00%, so the shortfall is the 4096-step reading (one step is 0.9% of a 10 deg step, against a 2% settling band), not the analysis.
- **Steady-state error** is within half a reading step, or one reading step with noise.
- **"The model's own frequency response"** means the nonlinear model's response at the experiment's amplitude. With Coulomb friction the small-signal linearisation differs by up to 0.7 dB and 4 deg at 3 deg amplitude.
- An independent review check, with friction and load removed, matched the closed-form transfer function within 0.07 dB and 0.3 deg from 0.5 to 6 Hz.

### Step 7. Command line and `check`, on the simulated servo

**Goal.** The first command a user or an agent can run end to end.

**Build.**
- `cli.py` with `init`, `check`, and `runs` (list recent runs, show one). Use the output format and exit codes under Architecture. Error messages say what went wrong and what to do next.
- `commands/check.py`, reporting pass or fail per item: the actuator responds; its identity matches the bench file; voltage and temperature are in range; no fault is reported; a small move in the positive direction increases position; the position at rest is near the expected zero; the device's own protections are present, listed as the adapter declares them; the bus sustains the sampling rate the other commands need.
- `--no-motion`, which skips the items that move the actuator and says they were skipped.
- `docs/agent-usage.md`: a short instruction file for a coding agent using the tool. It says when to run each command, how to read the JSON, what each exit code means, and that after a safety abort or a fault the agent must stop and tell the human.

**Done when.**
- `uv run servobench check --json` on a healthy simulated servo exits 0 with verdict `pass`.
- With each injected fault in turn (reversed direction, wrong zero, overheating, dropped replies), `check` exits 1, names the failing item, and the `next` field says something useful.
- With `--no-motion` the direction item is reported as skipped, not passed.
- A bench file with a missing limit gives exit code 2 and names the field.

### Step 8. Model fit, `characterize` and simulator export, on the simulated servo

**Goal.** Measured parameters for the servo model, with an honest statement of how well they are known, in a form a simulator can load.

**Build.**
- `analysis/fit.py`: fit the model's unknowns (controller gains, own inertia, viscous and Coulomb friction, torque limit, delay) by least squares, replaying the recorded commands through the model. Use several starting points. Estimate how well each parameter is determined. A parameter the data cannot determine, for example the torque limit when the servo never saturated, is reported as not identifiable. It is never filled in with a guess.
- `commands/characterize.py`: run a set of steps at several amplitudes and a stepped sine; fit on part of the data; validate on an experiment that was held out of the fit.
- A plot overlaying the measured response, the model with default parameters, and the model with fitted parameters, on the held-out experiment, with the error of each.
- `export.py`: write the fitted parameters as JSON with the conditions of the measurement (voltage, temperature, load, firmware version when known), and as a fragment for MuJoCo. Check the current MuJoCo documentation for the right attribute names instead of relying on memory.

**Done when.**
- Against a simulated servo whose parameters are hidden from the fit, with noise and jitter on, each identifiable parameter is recovered within 20%, and within 10% without noise.
- On the held-out experiment, the fitted model's error is clearly lower than the default model's, and both numbers appear in the output.
- An experiment set that never saturates torque reports the torque limit as not identifiable.
- Against a simulated servo with an effect the model does not have (add backlash for this test), the tool still returns a result, and the reported fit error is visibly worse. It does not claim a good fit.
- `uv run servobench characterize --json` on the simulated servo exits 0 and lists the files it wrote.

Passing this step proves the machinery, not the model. Whether the model describes a real HD1910 is only learned in step 12.

### Step 9. Feetech protocol layer

**Needs from the owner first.** Feetech's datasheet and register table for the HD-1910-C001, placed in `docs/reference/`. Until that table arrives, rule 8's provisional source applies (agreed 2026-12-06): the protocol layer and a register map built from Feetech's HLS table, every register marked as not confirmed on the HD1910. The "Done when" check on `docs/targets.md` is then met by rows marked provisional, and those rows are confirmed in step 10.

**Goal.** Correct packets and a correct register map, proven without hardware.

**Build.**
- Record the register table's facts in `docs/targets.md`: addresses, sizes, units and scaling, which registers are persistent, the built-in protections, and which protocol family the servo follows. Cite the document.
- `adapters/feetech.py`: packet framing, checksum, the read and write instructions, and reply parsing with every error bit surfaced.
- `adapters/hd1910.py`: the register map and conversion between register values and SI units, built only from the recorded table. Mark each writable register volatile or persistent.
- A guard in the adapter: a write to a persistent register is refused unless a confirmation is passed in by a human-run command. No command in this plan passes it.

**Done when.**
- Packet encoding and decoding are tested against examples from the Feetech documentation, including a bad checksum and a truncated reply.
- Unit conversion is tested in both directions for every signal.
- A test proves that a persistent write is refused by default.
- `docs/targets.md` has no remaining "unknown" row that this step depends on.

**Stop and ask.** If the documents do not settle a register's meaning, size or scaling. Do not fill the gap from another Feetech model, except Feetech's HLS table as rule 8 allows.

### Step R1. `servobench replay`: a saved model scored on another run

Added 2026-12-07 with the owner, for step 12's comparison across loads. It needs no hardware and can be done while step 10 waits for the owner.

**Goal.** Score a `servo_model.json` from one `characterize` run on the held-out experiment of another run, under that run's own load, so the model can be tested on a condition it was not fitted on.

**Build.**
- A command `servobench replay MODEL_FILE RECORD_DIR`: read the fitted parameters from `MODEL_FILE` and the held-out experiment, load and conditions from the record; replay through `analysis.fit.replay`; report the RMS and mean absolute position error with units, the overlay plot, and both sets of conditions (load, supply voltage and temperature ranges, device, firmware) side by side. It never contacts an actuator and never writes under `runs/`.
- A parameter the file holds only as a combination (kd + viscous) is replayed as that combination, which gives the same dynamics while the torque is inside its limit. If the replay needs a value the file does not hold (for example, the predicted torque passes the lower bound given for a torque limit that is not identifiable), the command refuses and says which value and why. It never fills one in.
- Verdict `pass` when the replay ran and the error is reported; no tolerance is applied (`docs/PRD.md` section 14, item 5).

**Done when.**
- On the simulated servo, a model fitted at one load and replayed on a run at another load with the same hidden parameters gives an error near the noise floor; with a hidden parameter changed between the two runs (for example, Coulomb friction), the error is clearly larger and is reported as measured.
- A model file with a missing value that the replay needs is refused with the reason; a model file holding only kd + viscous replays.
- Tests cover the units of every reported value and that nothing is written under `runs/`.

**Stop and ask.** If scoring across loads needs a parameter that the model does not have, such as one that depends on the load. That is a change to the model and needs the owner.

### Step 10. HD1910 adapter, read-only, on the bench

**Needs from the owner first.** One spare servo, the URT2 adapter, power, and the bench rows of `docs/targets.md` filled in. The owner is present and has given the go-ahead for this session.

**Goal.** Talk to a real servo without moving it.

**Build and run, with the owner.**
- Open the port, ping the servo, read the model and firmware version, position, voltage, temperature, and the servo's own limit and protection registers.
- Check the readbacks that decide whether step 9's provisional map holds, and stop and ask if one does not: byte order (2) is 0; angle resolution (30) is 1, which the angle conversions assume; operating mode (33) is 0, as Feetech's model page says (a third-party readback reported 4, whose control law no document gives); and every reply's status byte is 0. Record each confirmed register in `docs/targets.md` and set its `confirmed` flag in `adapters/hd1910.py` in the same commit. Writes stay refused until then.
- Measure the fastest sampling rate that stays reliable and the timing jitter, and record both in `docs/targets.md`.
- Complete the adapter's describe from what was actually read.
- Add hardware tests under a marker that is skipped unless explicitly enabled.

**Done when.**
- The read-only conformance tests pass on the real servo.
- `servobench check --no-motion --json` runs against the real servo and its readings are plausible to the owner (position changes when the horn is turned by hand, voltage matches the supply).
- The measured sampling rate and jitter are recorded.

**Stop and ask.** If the model or firmware version does not match the documents, or any reply shows an error bit.

### Step 11. First motion and conformance on the bench

**Needs.** The pendulum arm fitted, the bench file written by the owner with conservative limits, the owner present with a hand on the power.

**Goal.** Move the real servo, starting as small as possible.

**Run, with the owner.**
- Agree the first move with the owner before sending it: a step of a few degrees at the centre of travel.
- Run `check` with motion.
- Run one small `step` experiment and one `hold` through the normal runner, rehearsal included.
- Run the full conformance suite with the hardware marker enabled.
- Deliberately trigger one safety abort in a harmless way the owner agrees to, for example a temperature limit set just above the present temperature, and confirm the servo ends in its safe state.

**Done when.**
- `check` passes on the real servo.
- The conformance suite passes on the real servo.
- The deliberate abort ends in the safe state with exit code 3 and a complete run record.
- The owner has seen each of these happen.

### Step 12. `characterize` on the real servo: the first public result

**Goal.** The result that proves the tool: simulated against real response, before and after using measured parameters.

**Run, with the owner.**
- Run `characterize` on the bench servo with the pendulum load.
- Compare default and fitted models on the held-out experiment.
- Look at where the fitted model still disagrees with the servo, and write down what the model is missing. Backlash, voltage dependence and temperature dependence are likely candidates, but report what the data shows.
- Amended 2026-12-06 (owner's agreement, `docs/PRD.md` section 14): on the same held-out data, also compare (a) servobench's own fitted model, (b) BAM fits from step B2 on data from step B3, and (c) the public HD1910 fits: LuwuDynamics' `1910_m6.json` through BAM's `STS3215Actuator` with firmware P 5 (what the Microduck training uses today), and, if the owner agrees, JoyandAI's M1 to M6. The sets were measured under different supplies, controllers and gains (the Microduck audit says JoyandAI's "cannot just swap JSON"), so each is replayed under its own published conditions, and each set's conditions are stated next to its error. The result is an independent check of the public fits with the conditions recorded, not "the first HD1910 identification". Parameter files from other projects are loaded for the comparison only after their licence is checked, and are not stored in this repository without the owner's agreement.
- Amended 2026-12-07 (owner's agreement, `docs/PRD.md` section 14, item 5): run `characterize` a second time at a second load, one of step B3's loads, agreed with the owner. Its inertia and gravity moment should differ clearly from the first load's (about twice), and it must stay inside the bench limits.
- servobench's own model is compared across loads only. Its gain is in N·m/rad and the HD1910 register's scaling is unknown (`docs/targets.md`), so it is not compared across kp.
  (a) The servo's own parameters fitted at each load (inertia, viscous and Coulomb friction, torque limit, delay) are listed side by side with their uncertainties. They describe the servo, not the load, so a difference larger than the uncertainties is a finding.
  (b) The model fitted at each load is scored with `servobench replay` (step R1) on the held-out experiment of the other load.

**Done when.**
- The run completes without a safety abort and produces the overlay plot, the fitted parameters with their identifiability, and the export files.
- The held-out error of the default and fitted models is reported as measured. If the fitted model is not clearly better, that is the finding: report it and investigate the cause. Do not adjust the comparison until it looks good.
- The held-out error of each parameter set in the comparison above is reported the same way, with the conditions each was measured under. Each set is run as published; none is adjusted to look better or worse.
- One table of held-out errors: a row per parameter set (servobench's model, each BAM model, each public fit) and columns for within one condition, across kp and across load. Each cell states the conditions behind it; a cell that does not apply is left empty with the reason (for example, servobench's model across kp). No tolerance is applied to these errors; the owner may set one once this data is in.
- `docs/targets.md` records the measured parameters and their conditions.

**Stop and ask.** Before improving the model. Which effects are worth modelling is a decision to make with the owner, with the data in front of you.

### Step 13. `tune`

**Goal.** Adjust the servo's position gains to meet a stated target, and never leave it worse than it was.

**Build.**
- `commands/tune.py`: take a target such as maximum overshoot and settling time; measure a baseline; propose gains using the fitted model; rehearse; apply as a volatile write; measure; keep the change only if the target is met or the result is better than the baseline, otherwise restore the original gains.
- The command prints the final gains and never stores them persistently. Making them permanent is left to the owner.

**Done when.**
- On the simulated servo, a mistuned controller is brought inside the target, and a case where no gains can meet the target ends with the original gains restored and verdict `fail`.
- An interrupted run restores the original gains.
- With the owner present, the same works on the bench servo.

**Stop and ask.** If step 9 showed the HD1910's gains can only be written persistently. Then `tune` needs a different design and the owner's decision.

### Step 14. `check` across the Microduck's 15 servos, read-only

**Needs.** The assembled or part-assembled robot, with its own software not driving the servo bus, and the owner present.

**Goal.** Find wiring and setup mistakes across the whole robot without moving it.

**Build.**
- Extend the simulator to a bus carrying several servos, so this step can be developed and tested without the robot.
- A bus scan and a `check --no-motion` over a list of IDs, reporting per servo: present or missing, duplicate IDs, voltage, temperature, faults, position at the current pose, and the protection settings.
- A summary table and one verdict.

**Done when.**
- On the simulated bus with 15 servos, a missing servo, a duplicate ID and an overheated servo are each found and named.
- With the owner, the scan runs on the real robot and the owner confirms the report matches what they see.

Motion experiments on the assembled robot are out of scope. A sweep on one joint could drive a leg into its limit or tip the robot.

### Step 15. Release preparation

**Goal.** A stranger can install the tool, run it on the simulated servo in ten minutes, and understand what it measured on the real one.

**Build.**
- `README.md`: what the tool is; the step-12 plot and numbers on the first screen; install; a first run on the simulated servo; the safety model, including the honest limits; what is not supported; credit to BAM with the ICRA 2025 citation (`docs/PRD.md` section 14).
- The upstream changes for BAM listed in `docs/PRD.md` section 14, prepared as branches or patches. Opening each pull request needs the owner's go-ahead.
- `docs/writing-an-adapter.md`: the contract, how to run the conformance suite, and how to hand the task to a coding agent.
- The measured HD1910 parameters and their conditions as data files, under the data licence the owner chooses.
- A changelog and a version.

**Done when.**
- Following the README from a clean checkout reaches a passing `check` on the simulated servo.
- A fresh coding-agent session, given only `docs/agent-usage.md` and the installed tool, can run `check` on a faulty simulated servo and correctly report what is wrong.
- The owner has reviewed the README and the published data.

**Stop and ask.** Before creating a public repository, pushing, or publishing a package.

### Step L1. Read-only sim-versus-real diagnosis of a running policy (later; not started)

Added 2026-12-08 with the owner (`docs/PRD.md` section 8, item 4, and section 12). It is labelled L1 so that step 15 (release preparation) keeps its number. It is not started and is not part of the servo stage.

**Goal.** Show, joint by joint, where a policy running on the assembled robot diverges from simulation driven by the measured servo model, without servobench moving the robot.

**What.**
- A walking policy, for example Microduck's ONNX policy, runs on the assembled robot as it normally does, driven by the robot's own software. servobench sends no motion commands. It only records the joint commands and the readbacks (position, and speed, load, voltage and temperature where available) through the existing read-only path, as step 14's `check --no-motion` does (`describe`, `read`, `read_faults`). It never calls `run_experiment`, which turns torque off on exit.
- The same command sequence is replayed in simulation through the measured servo model, using step R1's `servobench replay` with servobench's own model or the BAM export.
- Output: a per-joint comparison with the error and its units, an overlay plot, the recorded conditions side by side, and a ranking of which joints or servos diverge most. It also says plainly what cannot be told apart; for example, a policy problem cannot be separated from a model problem without more data.
- Needs real servo data from step 12 first. Which signals can be read at the policy's rate across 15 servos is measured in step 14.

**Done when.** To be agreed with the owner after step 12.

### Steps for BAM

The direction was agreed by the owner on 2026-12-06 (`docs/PRD.md` section 14). The owner confirmed the same day that B1 and B2 come before step 9; they need no hardware and run while step 9 waits for the register table. B3's place after step 11 is still a proposal.

#### Step B1. `export-bam` and the load fields BAM needs

**Goal.** Any servobench run record can be turned into a BAM raw log that BAM's own code accepts, with every value in the unit BAM expects.

**Build.**
- Bench file: the load as BAM describes it, a point mass at the tip and a uniform arm, each with its mass, and the length, all with units. The parser and the template gain the new keys (see the 2026-11-16 note on `limits.py`); the owner's own `bench.toml` is never edited by the tool. Decide with the owner how the existing single arm mass maps onto the two masses, and whether `model.py` (a point mass) should use the same split.
- `export_bam.py` and a command `servobench export-bam RUN_DIR...`: from `run.json`, `samples.csv` and `commands.csv`, write BAM's header (`mass`, `arm_mass`, `length`, `kp`, `vin`, `motor`, `trajectory`) and `entries[]`. `torque_enable` per sample comes from the recorded enable and disable times. `kp` is the firmware register value the run used, recorded in the run; a run without one is refused, not filled in. `load` is written only if the record has a measured value with a stated scaling; otherwise the refusal or the placeholder is decided with the owner and stated in the output.
- Positions are converted to BAM's convention (radians, zero with the arm hanging down); the bench file's zero is used and stated.

**Done when.**
- Exported simulated runs load with `bam.logs.Logs`, build a `bam.testbench.Pendulum`, and replay through `bam.simulate.Simulator.rollout_log` without error.
- Unit tests cover each field's unit and sign, the hanging-down zero, torque-enable edges, and a refused record (missing `kp`, missing load fields).
- Several exported runs of one experiment set pass `Logs.make_batch` (same keys, similar lengths), or the command says why not.

**Stop and ask.** If the run record lacks something BAM needs and the only way to supply it is a guess.

#### Step B2. BAM fit loop on simulated data

**Goal.** `servobench fit-bam --model m1..m6 --actuator NAME LOG...` returns a verdict, the fitted parameters and a held-out error, using BAM's models but servobench's own loop, records and output. Changed 2026-12-06 with the owner: a separate command that reads BAM logs, not an option of `characterize`, because BAM's fit wants its own data (one trajectory at several kp values, from step B3), and `characterize` would rerun experiments; and least squares from several starts instead of Optuna's CMA-ES, because on BAM-simulated logs CMA-ES with 1500 trials per start ended in false minima (kt and R 40 to 98 % off) while least squares from random starts found the true parameters from half of them. Optuna and cmaes are not dependencies.

**Build.**
- `analysis/fit_bam.py`: least squares (scipy) from several starts over the BAM model's parameters, any of which can be held fixed at a stated value with its source (a datasheet, a measurement) and only the rest fitted, on the position residual of `Simulator.rollout_log` with the control recomputed, as BAM simulates; the mean absolute error BAM scores by reported beside the RMS; a fixed seed; the number of starts, the evaluations and the time stated in the output; validation by holding out every run of one `kp`, as BAM does.
- Output: the BAM params JSON (loadable with `bam.model.load_model`, written only when every fitted parameter is identifiable), the conditions of each log (load, supply, kp, trajectory), the held-out error of the fitted model beside that of BAM's initial values (one model per run; compare models by running it once per model), and the overlay plot.
- Only importable BAM modules are used; `bam.fit` is never run as a subprocess.
- The extra is optional: without it, `fit-bam` exits 2 with a message saying how to install it.

**Done when.**
- On logs generated by BAM's own simulator from known parameters, every parameter the data determines is recovered within 10 % without noise and 20 % with noise (step 8's tolerances, agreed with the owner 2026-12-06), and every parameter the data cannot determine is reported as not identifiable, with no value. A free fit that cannot tell several parameters apart must say so; JoyandAI found exactly this on a real HD1910 (`microduck_rl`, `docs/feetech_hd1910_pendulum_results.md`: free fits gave error_gain 2 to 6.5 against a measured 0.163), which is why the agreed test is the reporting, not only the recovery.
- With some parameters held fixed at their true values, the rest are recovered within the same tolerances, and the output lists which were fixed and from what source.
- On simulated servobench runs exported by B1, the command exits 0, lists its files, and reports the held-out error as measured, with no claim that the servobench simulator is a BAM model.
- The core test suite passes with the extra not installed.

**Stop and ask.** If BAM's Python pin blocks installation on the agreed Python version.

#### Step B3. BAM acquisition set on the bench

**Needs.** Steps 9 to 11 done; step 9 shows that the position P gain can be written to volatile memory; the owner present.

**Goal.** Data BAM can fit, recorded safely: BAM's trajectories at several P gains and loads, through the normal runner.

**Build and run, with the owner.**
- BAM's trajectories as servobench experiment specs, rehearsed and checked against the bench limits like any other. Travel and torque-off phases are agreed with the owner first: BAM's own set swings to about ±90° and drops the arm with torque off, and neither is assumed.
- Several P gains, each a volatile write restored after the run. The values are agreed with the owner from step 9's register table, not copied from BAM's STS3215 set.
- Several loads, each recorded in the run. Added 2026-12-07 with the owner: at least two loads, and every load is run at every P gain in the set, so that each load and each gain can be held out on its own.
- `fit-bam --holdout-log PATH` (repeatable): hold out exactly these logs instead of choosing by kp. `fit.json` records the held-out logs and the rule used, as it does now. This part needs no hardware and can be built and tested on simulated logs before the bench session.

**Done when.**
- The set completes with no safety abort, each run's record complete, and `export-bam` turns the set into logs that pass `Logs.make_batch`.
- Every gain written was restored, shown by a read-back after the set.
- For each BAM model fitted, three held-out errors are reported, each with the conditions of its training logs and of its held-out logs: (1) within one condition: one log held out whose load and kp both also appear in training; (2) across kp: every log of the highest kp held out (fit-bam's default); (3) across load: every log of one load held out. The three splits are written into the step's notes before any fit is run and are not changed after the errors are seen. The errors are reported as measured; no tolerance is applied.

**Stop and ask.** If a trajectory the owner agreed to is refused by rehearsal or the limits: report it, do not loosen anything.

## After the servo stage: FOC with ServoHub

This is an outline only. Write a detailed plan for it when step 15 is done, using what the servo stage taught.

1. Build ServoHub's software-in-the-loop project and confirm it runs.
2. Recover the MAVLink source dialect file. The Python host cannot be generated without it.
3. Learn from the owner what `servo_host` already does, and reuse its protocol layer.
4. Write a ServoHub adapter that talks to the software-in-the-loop build. The contract should need few changes; note every change it does need.
5. Use the on-board capture for high-rate data, and add frequency-response measurement of the loops.
6. Firmware work, each item agreed with the owner first: wire the trace recorder into the control loop, expose it over the bus, verify the units still marked unverified, confirm the behaviour on lost communication, and define how a fault is latched and cleared by a human.
7. Move to the real board.

Design choices in the servo stage that this depends on: the narrow adapter contract, explicit units, declared capabilities, and the adapter-owned clock.

## Notes for the next session

Add dated, one-line notes here when a step leaves something the next session must know.

- 2026-12-08: Added with the owner: step L1, a later-stage placeholder for a read-only sim-versus-real diagnosis of a deployed policy (`docs/PRD.md` section 8, item 4; open questions in section 12). Placed after the servo stage, before a whole leg or robot; labelled L1 so step 15 keeps its number. PRD section 10 gains a clarifying note that read-only recording of a policy the robot runs itself is not a multi-joint motion experiment. Not started; its "Done when" is agreed with the owner after step 12.

- 2026-12-07: Owner's decisions: models are also scored across conditions (PRD section 14, item 5). Step R1 (`servobench replay`) is added before step 10 and needs no hardware; B3 runs every load at every kp and gains `fit-bam --holdout-log`; step 12 adds a second load and one table of errors within one condition, across kp and across load. No tolerance on these errors until the owner sets one from real data. `fit-bam` already scores across kp by default (it holds out the highest kp).

- 2026-12-06: Step 9 done, on the provisional HLS table (rule 8). Sources, with commits, are in `docs/targets.md` section 1. `adapters/feetech.py` encodes PING, READ, WRITE, REG WRITE, ACTION, SYNC READ and SYNC WRITE only (never RESET, calibration, restore, backup or restart) and is tested against every worked example in Feetech's protocol page. `adapters/hd1910.py` is the map in `docs/targets.md` section 1.2 (a test checks the two agree); signed values are sign and magnitude (BIT15, or BIT10 for load), as Feetech's `HLSCL.cpp` decodes them. Every write is refused for now: EEPROM registers and opening the lock flag need a `PersistentWriteConfirmation`, and no register is confirmed on the HD1910. Feetech's model page (feetechrc.com/510257) gives mode 0 as the default and lists modes 0 to 2; the reported mode 4 is a third-party lead, settled by step 10's readback. That the reply's status byte uses register 65's bits is an assumption: `status_faults` names every set bit either way.

- 2026-12-06: Step B2 done (`servobench fit-bam`). Owner's decisions: a separate offline command, and least squares from several starts (default 8) instead of CMA-ES. `max_velocity` is searched only up to the fastest goal speed in the fitted logs (above it the residual is flat and starts get stuck); a fit at that cap is not identifiable, with a lower bound. Unseen directions use the column-normalised Jacobian with a floor of 1e-6 of the largest singular value (on a small slow sine, kt, R, error gain and viscous friction trade off at 1e-8), and the reason names the tangled parameters. A fit at a non-zero BAM bound is not identifiable. BAM tests: `UV_PROJECT_ENVIRONMENT=.venv-bam uv run --python 3.12 --extra bam pytest -m bam` (10 passed, about 4 min). On B1's simulated step exports the result is `partial`: armature, q_offset and max_velocity are not determined by short steps; B3's data is what BAM's fit needs. BAM has no HD1910 actuator; the actuator model for it is still open (PRD section 14).

- 2026-12-06: Owner decisions: rule 8 has a provisional register source (Feetech's HLS table, each register confirmed by readback before use, volatile writes only); rule 6 covers Microduck's `firmware/` too (cross-check addresses only); B2's tolerances are step 8's, with fixed parameters supported. The owner will ask Feetech or the seller for the HD-1910-C001 memory table, asking about mode 4's control law, lost-communication behaviour and the protection registers. Leads from the research session, not yet checked here: the HD-1910-C001 spec PDF (JoyandAI/OpenMicroDuck) has no register table; JoyandAI/microduck_rl (Apache-2.0) has an archived HLS table and HD1910 readbacks (firmware 3.46, mode 4, P/D 32/40 at 50/51).

- 2026-12-06: Step B1 done. Owner's decisions: `[load]` is now BAM's pendulum (`tip_mass`, `arm_mass`, `length` to the tip; the old `mass` key is refused with a message), and `servobench.model` uses the same inertia `(tip + arm/3) L^2` and gravity moment `(tip + arm/2) g L`; the template keeps 50 g at 100 mm with `arm_mass = "0 g"`, so every simulated figure noted above is unchanged. `kp` for `export-bam` is given by the user (`--kp`) until an adapter records the firmware P register (steps 9 and 10); make the HD1910 adapter read and record it in run.json, and let `export-bam` take it from there. Run records now keep `bench.load`; older records are refused by `export-bam`.
- 2026-12-06: The `bam` extra applies only on Python 3.12 (BAM's pin). The core suite runs on 3.14 with `tests/test_bam_compat.py` skipped; with BAM: `UV_PROJECT_ENVIRONMENT=.venv-bam uv run --python 3.12 --extra bam pytest` (654 passed on 2026-12-06). BAM's gravity term (`Pendulum.compute_bias`) is the gravity torque itself, with servobench's sign, and position zero is hanging down in both, so positions are exported unconverted.
- 2026-12-06: For B2: BAM's `make_batch` cuts a batch to its shortest log, and `characterize`'s experiments last 2.5 s to 12.5 s, so fit BAM on several runs of one spec (or one length), not on a `characterize` set as it is. Replaying servobench's simulated runs through BAM's STS3215 model gave 0.16 to 0.6 deg mean error; that compares two different models and means nothing about either.

- 2026-12-06: Direction change agreed by the owner (relayed from a research session in another window, facts re-checked here against BAM commit `279c482`): build on BAM for the friction model and fit; servobench owns safe acquisition and trustworthy data. See `docs/PRD.md` section 14 and the proposed steps B1 to B3. The owner then placed B1 and B2 before step 9; the other open questions are in PRD section 12. Two corrections to the relayed findings are recorded in PRD section 14: public HD1910 BAM parameters already exist (Luwu, JoyandAI), and BAM's `brutal` trajectory no longer exists.

- 2026-11-16: Second review, for steps 9 to 11: `Description.call_time_max_s` is now required: the longest any one adapter call takes to return or raise, whether or not the device answers. The Feetech adapter must set the serial port's read and write timeouts (counting any retries it makes) so that every call keeps to it, declare that worst case, never wait on the bus without a timeout, and pass the conformance tests on it, including the one for a device that does not answer (`ConformanceTarget.make_silent`, for example an id no servo on the bus has).
- 2026-11-16: Second review: the runner refuses an adapter whose `call_time_max_s` is more than half of `sample_gap_max` (`GAP_CALLS_MIN` = 2), states the worst case from the last good reading to the stop request as `sample_gap_max + call_time_max_s` (`runner.stop_time_max_s`, 0.22 s on the simulated servo with the template), and stops a run on any call longer than declared (`call_time_exceeded`, exit 4). The factor of two and the template's 200 ms were reasoned on the simulator only; in step 10, measure the real servo's longest read (`check`'s bus item reports `read_time_longest_s`) and settle both with the owner.
- 2026-11-16: Second review, for step 9 and the owner: the host cannot stop the actuator while a call is blocked, or at all if the computer hangs or the cable is pulled; only a safe state the device enters by itself on lost communication covers that. Find out from Feetech's documents whether the HD1910 has one, and record it in `docs/targets.md` and in the adapter's `safe_state_on_comm_loss`. No host-side watchdog thread was added: a second writer on the half-duplex bus during a pending transaction is a hazard of its own.
- 2026-11-16: Second review: the CLI writes a `safe_state_not_confirmed` summary to stderr, flushed, before stdout, and a stream that cannot be written never raises or changes the exit code (its descriptor is pointed at the null device so the interpreter's flush at exit cannot turn the code into 120). New `[sim]` fault `ignores_safe_state` produces that verdict from a bench file. Any later command (`tune`, step 13) must return through `cli._emit` and never print on its own.
- 2026-11-16: Second review: the earlier note's second half (an unreadable latest record dropping the cross-invocation cool-down) is fixed: `records.records_for_cooldown` counts a directory named like a record whose `run.json` cannot be read as a run of this actuator that ended at the end of the second the time in its name gives (corrected in the third review, below; just now if that time is invalid or in the future), and `check` and `characterize` say which record and how the owner gets out (repair or move it). It counts for every actuator, since the target in a name cannot be trusted; for step 14 with 15 servos, one corrupt record delays them all by one cool-down, which the owner may want narrowed.
- 2026-11-16: Third review: a run directory's name holds whole seconds, cut down, so taking its time as the end of an unreadable record's run placed the end up to a second too early and a corrupt record could let a short cool-down run out early. `UnreadableRecord.assumed_end` now takes the end of that second, and just now while that second is the current one (not a record with no usable time: `needs_human` stays false). Left for the owner: after `safe_state_not_confirmed`, the record's `ended_utc` is when the tool gave up, not when the actuator was made safe (a human cuts its power later), so the next invocation's cool-down counts from too early; the tool cannot know when power was cut, and what to do (refuse until the owner says, or count from the first later invocation) is the owner's decision.

- 2026-11-16: Review fixes: new required bench-file setting `[runner] sample_gap_max` (template "200 ms"): the longest an enabled actuator may go without a good reading, and how far a run may overrun its plan. 200 ms was sized on the simulated servo (three missed replies at its 20 ms timeout cost about 90 ms); for steps 10 and 11, set it with the owner from the real bus's reply timeout and rate, and any bench file written before this needs the key added by its owner.
- 2026-11-16: Review fixes: the runner refuses a spec whose segments are shorter than `SEGMENT_PERIODS_MIN` (10) sampling periods or whose period does not fit `GAP_PERIODS_MIN` (4) times into `sample_gap_max`, and stops a run that falls behind its plan (stop kind `behind_schedule`, exit 4); both constants assume a pass of the loop takes at most three transactions and should be checked against the real servo's timing in step 10.
- 2026-11-16: Review fixes, for step 13: `tune` must run inside `runner.watch_safe_state()`, pass every result it records or returns through `commands.keep_safe_state_report`, and report a failed write with `commands.record_not_written`, as `check` and `characterize` do; then an unconfirmed safe state can never be replaced by a later failure.
- 2026-11-16: Found in the review and left for the owner: the frozen-reading check is reset by any change in the reading, so a stuck sensor that flickers by one step is never "frozen" (the follow check still catches it once the commands move away); and `records.latest_enabled_run` skips an unreadable record, so a corrupt latest record lets the cross-invocation cool-down fall back to `start_temperature_max` only.

- 2026-11-16: For step 12: `characterize` swings the arm slowly to +/-40 deg (the gravity sweep; half the command range on the narrower side of zero, at most 40 deg) as well as stepping about 12 deg; agree that travel with the owner before the first run. On hardware it takes about 5 min, mostly four 60 s cool-downs.
- 2026-11-16: For step 12: the experiment set is sized by the default placeholder model with a 20 % speed margin; a real servo more than about 25 % faster will be aborted on `speed_max` in the first experiment. That is a finding for the owner, not a reason to resize silently.
- 2026-11-16: For step 12: `GOOD_FIT_NOISE_RATIO` (1.5) and the noise floor were calibrated on the simulated servo only (a correct model scores 0.89 to 1.12; 0.5 deg of backlash 1.64 to 1.70; 0.3 deg is not caught). Revisit both with the owner once real data shows its own noise and timing.
- 2026-11-16: For step 13: under the template's limits only kd + viscous is measured, never the split, and the torque limit only as a lower bound; proposing a new kd needs a decision on that split (or an experiment that saturates, which the template's speed limit forbids).
- 2026-11-16: The MuJoCo fragment was checked by loading it in MuJoCo 4.0.1 (installed in a throwaway environment, not a dependency): every attribute lands where intended, and a 10 deg step differs from `servobench.model` by at most 0.074 deg at a 2 ms timestep. Nothing in the test suite runs MuJoCo.
- 2026-11-16: Backlash in the simulator (`SimConfig.backlash_rad`) and hidden servo parameters are set only from Python, not from bench.toml, so `characterize` on the command-line simulator always measures the default model (fitted and default errors equal).

- 2026-11-16: For steps 10 and 11: `check`'s zero item assumes the actuator is at rest with torque off when check starts (a servo holding torque reads where it holds, not where the arm hangs); find out the HD1910's torque state at power-up, and whether its gearbox lets the 50 g arm fall to hanging at all, before trusting that item.
- 2026-11-16: For step 10: `check`'s bus item (200 back-to-back reads, 99 % answered, `[check] sample_rate_min` 100 Hz) and `temperature_rise_max` 3 degC were chosen against the simulated servo; revisit both with the owner once the real servo's rate, jitter and temperature step are measured. The cool-down across invocations finds the previous run by adapter name and device id, so the real adapter must report a stable `device_id`.
- 2026-11-16: The PRD says the tool "restricts what it will run" where a protection is missing; step 7 only reports it (`protections` is a warning, never a fail). What to restrict, for example longer experiments without `safe_state_on_comm_loss`, is a decision for the owner, not yet made.
- 2026-11-16: For step 14: `check --no-motion` calls only `describe`, `read` and `read_faults` (a test checks this), never `run_experiment` or `enter_safe_state`, so it can be reused on the assembled robot; `check` with motion must not be.

- 2026-11-16: Step 6's settling-time tolerance is open with the owner: at 4096 steps per turn the plan's 5 % (10 % with noise) is missed on an overdamped servo (5.6 %, 11.4 %), and on the default servo's 10 deg steps the analysis refuses many settling times as unresolvable (3 % overshoot against the 2 % band). The tests use the proposed tolerance, the larger of the plan's figure and the uncertainty the analysis reports.
- 2026-11-16: For steps 8 and 13: with Coulomb friction the model's frequency response depends on amplitude (at 3 deg it differs from the linearisation by up to 0.7 dB and 3.8 deg, at 1 deg by 2 dB and 11 deg), so fit by replaying through `model.simulate`, not a linear transfer function; and `tune` on settling time needs steps of 14 deg (the template's largest) or a decision, because 10 deg steps sometimes get none (with noise, 17 of 180 steps of 10 and 14 deg; without, both 10 deg return steps).
- 2026-11-16: For step 7: the analysis warns on a reversed direction but does not judge the zero; a wrong zero shows only as `position_before_enable_rad` and a steady offset, so `check` must compare those with the bench's zero itself.
- 2026-11-16: Two paths reach an actuator outside `run_experiment`, reported to the owner at step 4 and not yet decided: the conformance suite's `motion` tests command the adapter directly (step 11 runs them on the real servo), and `write_parameter` is not routed through the runner (step 13 writes gains; rehearse them by passing `rehearsal_params`, and settle with the owner how the write itself is guarded).
- 2026-11-16: `run_experiment` enters the safe state (torque off) on every exit, refusals included, so it must never be used on the assembled Microduck; step 14 stays read-only and must not call it.
- 2026-11-16: The time-based cool-down is remembered per adapter object in one process only (adapter clocks are not comparable across processes). A CLI that runs one experiment per invocation (step 7) gets only the `start_temperature_max` check unless it also reads the previous run record's end time.
- 2026-11-16: The monitor refuses an adapter that cannot read `current_a`, `voltage_v` and `temperature_degc`. If the HD1910 reports only a raw "load" (step 9), how `current_max` is enforced is a decision for the owner, not a check to drop.
- 2026-11-16: Measured through the runner, with the default model, the template's arm and its 180 deg/s `speed_max`: a 14 deg step peaks at 174 deg/s and passes rehearsal, a 15 deg step peaks at 181 deg/s and is refused. Speed, not torque saturation (about 32 deg), is what limits step size under the template.
- 2026-11-16: Suggested step-7 mapping of `Outcome` to exit codes: completed 0 or 1 (by analysis); refused with stop kind `spec_invalid` or `adapter_unsuitable` 2; other refusals, aborted and interrupted 3; error 4; `safe_state_not_confirmed` 4 with the summary shown first and in full.

- 2026-11-16: On the default simulated servo, any step big enough to saturate the torque limit (above about 32 deg) peaks above 380 deg/s, past the template's 180 deg/s `speed_max`; a saturating experiment for step 8's torque-limit identification would be aborted by the safety monitor under the template's limits, so it needs a decision (a bench file with a higher speed limit for that test, or another experiment), not a loosened check.
- 2026-11-16: `model.py` assumes the pendulum arm hangs straight down at position zero and is a point mass at its centre of mass (inertia m L^2). The bench rig must be mounted that way, or the bench file needs a hanging-angle setting, before step 11; raise it with the owner then.
- 2026-11-16: The contract has no dimension for a raw, unscaled device value (a Feetech gain register or "load" percentage, if the register table gives no SI scaling). Add one to `units.Dimension` and `contract.UNIT_SUFFIXES` in step 9 rather than passing a bare number.
- 2026-11-16: `limits.py` rejects unknown sections and keys so a typo in a limit cannot be silently ignored; a new bench-file setting (step 3's fault injection, step 4's starting temperature and missed-reply count) must be added to the field tables or `_SECTIONS` and to `TEMPLATE`. Temperatures are stored in degC (`_degc`), not kelvin.

- 2026-11-16: Before any public push (step 15): the workshop transcript in `docs/reference/` is other people's talks and is in the git history from the first commit, and commits so far carry a neutral author identity because git has none configured. Raise both with the owner then. Update 2026-12-07: the repository is already public on GitHub; the owner agreed that the transcript may stay public. Author identity: the owner chose to leave the published history as it is; from 2026-12-07 this repository's git config uses `woertedetiankong <47322297+woertedetiankong@users.noreply.github.com>` (GitHub's noreply address, so no real email is published).
- 2026-11-16: The owner confirmed the name `servobench` and the Apache-2.0 licence. Step 1 does not need to ask again.
- 2026-11-15: Plan written. No code exists yet. The development machine is macOS with Python 3.14, `uv` 0.11 and `git` installed. The project folder is not yet a git repository.
