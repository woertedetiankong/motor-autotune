# Product requirements: actuator bench tool for coding agents

Status: agreed direction as of 2026-11-15. This replaces the original autotune-first PRD, which is kept in `docs/archive/` for history.

Amended 2026-12-06: the owner agreed to build on Rhoban's BAM (Better Actuator Models) for the friction model and the fit, and to keep servobench focused on safe acquisition, verification and trustworthy data. See section 14. This amendment is written down so the owner's co-builder can review it.

Working name: `servobench`. The name is a placeholder until the owner confirms it (see section 12).

## 1. Summary

A command-line tool that lets an engineer, or the coding agent working for them, run safe, bounded experiments on one actuator and get back measured facts.

A coding agent such as Claude Code or Codex can write motor and robot code, but it cannot see the hardware. Today the engineer flashes, watches a scope or a plotter, and describes the result in words. This tool closes that loop: run an experiment, get a verdict and a few numbers, check whether a change worked.

The tool works with no AI attached. An agent is one more way to drive it.

## 2. Who it is for

- Robotics engineers who bring up, characterize and tune actuators: smart servos, CAN actuators, and their own motor-control boards.
- Engineers who use a coding agent day to day and want it to verify its own work on real hardware.
- Builders of small legged robots and servo arms who need simulation to match the real actuator.
- Students of the owner's motor-control courses, who are also the first test users.

## 3. What it does

Three commands, each usable on every supported actuator:

| Command | Question it answers | Result |
|---|---|---|
| `check` | Is this actuator alive and set up correctly? | Pass or fail per item: responds, identity, direction, zero, limits, voltage, temperature, bus rate |
| `characterize` | How does this actuator actually behave? | Response metrics, measured model parameters, a simulated-versus-real plot, parameters exported for a simulator. With the optional BAM extra, BAM's friction models can be fitted to the same records (section 14) |
| `tune` | Can the outer gains meet this target? | Before and after metrics against a stated target; the change is kept only if it is better |

Every command returns a verdict first, then a few numbers, then paths to the files it wrote. Every run is saved as plain files in the user's repository.

Loop tuning inside a field-oriented-control (FOC) drive is a later stage, not part of the first release (see section 8).

## 4. The three parts of the tool

| Part | Runs on | Does | Language |
|---|---|---|---|
| Host tool | The engineer's computer | Runs experiments, analyses data, writes reports, exposes the commands | Python |
| Board-side component | The motor controller | Everything that must be fast or must be trusted: capture, test-signal generation, limits, safe state, fault latching | C |
| Contract | Shared | Signals, parameters, units, declared capabilities | Schema |

In the servo stage only the host tool is built, because the servo runs the manufacturer's closed firmware. The board-side component arrives with the FOC stage.

## 5. Safety requirements

These are mandatory. They are written as layers because no single layer can carry the guarantee.

1. **Physical layer.** The engineer has a way to cut power. The tool's documentation says so plainly and the tool never claims to replace it.
2. **Board layer.** Limits on current, temperature, position and speed act on the board without waiting for the host. The board enters a safe state by itself when communication is lost. A fault stays latched until a human clears it.
3. **Host layer.** The tool rejects a command before it reaches the actuator if it has no unit, a wrong unit, or a value outside the bench limits. It watches every sample during an experiment and aborts on a limit. It respects a thermal budget and a cool-down between experiments.
4. **Agent layer.** An agent can only do what the three layers below allow.

Specific rules:

- **Units are always explicit.** A bare number is rejected. (In the workshop that motivated this project, a degrees-for-radians mix-up produced a rotation about 60 times too large.)
- **Rehearsal is enforced.** Every experiment runs in simulation first, inside the same command, and the real run happens only if the rehearsal stays inside the limits. The agent cannot skip it.
- **Changes are measured.** Every change is compared against a baseline and reverted if the result is worse.
- **A human recovers from faults.** The tool offers no command that clears a device fault.
- **Capabilities are declared.** Each adapter states which protections its hardware really has. Where a protection is missing, the tool says so and restricts what it will run.
- **Honest limits.** An agent with a shell can edit files and open the serial port directly. Host-side checks are therefore a second line of defence, not the guarantee. The guarantee has to come from the board and the physical layer.

Real hardware and firmware are changed only with the owner's explicit agreement.

## 6. Agent use

- The interface is a command-line program with a JSON output option, clear exit codes, and error messages that say what to do next.
- A short instruction file tells an agent when to run each command and how to read the result.
- The commands are a thin layer over a Python library.
- MCP is not in the first version. It can be added later as a thin wrapper over the same library.
- The tool is not an agent harness and does not depend on one. Claude Code, Codex and others are hosts.

## 7. Several boards

Engineers have several boards on hand, so the workflow must carry across hardware. The project does not promise to support every board itself. It provides:

- an adapter contract, the small piece of code that translates the tool's commands for one actuator;
- a conformance test suite that tells an adapter's author whether it is correct;
- instructions that let a user's own coding agent write an adapter;
- a simulated actuator, which is treated as a real target from day one so the contract is exercised early.

## 8. Targets and stage order

The owner chose this order on 2026-11-15: easy to hard, and the Microduck rebuild is happening anyway.

1. **Servo stage.** Feetech HD1910 smart servo on the bench, then across the 15 servos of a Microduck rebuild. Host tool only.
2. **FOC stage.** The owner's ServoHub firmware, first against its software-in-the-loop build and then on the board. Adds the board-side component, frequency-response measurement, and high-rate capture.
3. **Loop-tuning stage.** Current, velocity and position loop tuning on boards with open firmware.
4. **Later.** Added 2026-12-08 with the owner: the first later step is a read-only sim-versus-real diagnosis of a deployed policy, after the servo stage and before a whole leg or a whole robot. After it: a portable board-side C module for other people's boards, then a whole leg, then a whole robot.

   The diagnosis: a walking policy, for example Microduck's ONNX policy, runs on the assembled robot as it normally does. servobench sends no motion commands. It only records the joint commands and the readbacks (position, and speed, load, voltage and temperature where available) through the existing read-only path. The same command sequence is then replayed in simulation through the measured servo model, servobench's own model or the BAM export. The output is a per-joint comparison: the error with units, an overlay plot, the recorded conditions side by side, and a ranking of which joints or servos diverge most. It also says plainly what cannot be told apart; for example, a policy problem cannot be separated from a model problem without more data. Why: simulation that does not match the real robot is a common sim-to-real failure, and this diagnosis does not depend on the training framework (Isaac, MuJoCo). It builds on step R1 (`servobench replay`), step 12 and step 14, and it needs real servo data from step 12 first (section 12). It stays within the rule that the tool only reads on the assembled Microduck and never calls `run_experiment`, which turns torque off on exit (section 10).

Details of each target are in `docs/targets.md`.

## 9. Verification

- **Without hardware.** All development and automated testing runs against the simulated actuator, including fault injection for the safety behaviour.
- **Conformance.** Every adapter passes the same test suite.
- **Proof on hardware.** The servo stage is complete when the tool has produced, on a real HD1910, a plot of simulated against real response before and after using the measured parameters, with the data published. Since 2026-12-06 this includes a held-out comparison of servobench's own model, BAM fits on the same data, and the HD1910 parameters the Microduck training already uses (section 14).
- **User test.** `characterize` is given to five course students. The signal looked for is whether they run it on a second actuator without being asked.

## 10. Out of scope for the first release

- MCP server, graphical interface, agent harness.
- FOC inner-loop tuning.
- Multi-joint motion experiments on an assembled robot. On the assembled Microduck the tool only reads. Clarified 2026-12-08 with the owner: read-only recording of a policy that the robot runs itself, with servobench sending no motion commands, is not a multi-joint motion experiment. This is the later diagnosis in section 8; it does not change this list.
- Torque accuracy and efficiency measurement, which need a torque sensor or test stand.
- The runtime-agent problems reported at the workshop: model latency, cost per task, precise contact, task-completion detection.

## 11. Decisions made and why

| Decision | Reason |
|---|---|
| Debugging and characterization first, auto-tuning later | Computing gains is deterministic and already solved in commercial drives. Diagnosis and measurement are where a tool that an agent can drive adds something. |
| Define the user by the job, not the hardware | Most robotics engineers work at the actuator boundary: command in, measurements out. That boundary is the same for a servo, a CAN actuator and an FOC board. |
| Servo first, FOC second | Owner's choice: easy to hard, lower-risk hardware, and a visible result sooner. |
| Python on the host, C on the board | The host work is orchestration and analysis, where Python's ecosystem and low barrier to contribution matter. Fast and trusted work lives on the board. |
| Command line first, no MCP in version one | Coding agents already run command-line tools. MCP would add a second interface without adding capability. |
| Own code, permissive licence | The Microduck rebuild repository is personal non-commercial only, so nothing is copied from it. |
| Build on BAM for the friction model and fit; own the acquisition (2026-12-06) | BAM is a peer-reviewed, Apache-2.0 project that already does servo friction models well. Its acquisition side is thin (see section 14). Competing on model accuracy would redo published work; safe, well-documented acquisition is the gap. |

## 12. Open decisions for the owner

- **Name.** Decided 2026-11-16: `servobench`. It was free on the Python package index on that date; check again before the first public release.
- **Licence.** Decided 2026-11-16: Apache-2.0.
- **Data licence** for published servo measurements.
- **Bench rig.** Arm mass and length for the pendulum load, and the bench power supply.
- **ServoHub host software.** What `servo_host` already does, so the FOC stage reuses it instead of duplicating it.
- **BAM: Python version.** BAM 1.0.3 requires Python `>=3.12,<3.13`; servobench requires `>=3.11` and is developed on 3.14. Either the BAM extra requires 3.12, or the work waits until the upstream pin is relaxed (one of the proposed upstream changes).
- **BAM: default model.** Whether servobench's own model stays the default for `check` and for rehearsal, with BAM used only for fitting and export.
- **BAM: order of steps.** Decided 2026-12-06: B1 (`export-bam`) and B2 (the fit loop), which need no hardware, come before step 9. B3 (acquisition on the bench) after step 11 is proposed, not yet confirmed.
- **BAM: acquisition safety.** BAM's trajectories swing to ±90° and one drops the arm with torque off. Neither is assumed; each needs the owner's agreement on the bench.
- **BAM: other HD1910 parameter sets.** Whether step 12 also compares the public HD1910 fits in JoyandAI's `microduck_rl` (section 14), and the licence of each parameter file before it is used or stored (GitHub reports JoyandAI's `microduck_rl` as Apache-2.0 and its `OpenMicroDuck` with no recognised licence; Luwu's not checked).
- **Later: read-only sim-versus-real diagnosis of a deployed policy** (added 2026-12-08; section 8, plan step L1). Three open questions: when to start it (the proposal is after step 12 has real servo data); which signals the HD1910 can read at the policy's control rate (for example 50 Hz) across 15 servos, to be measured in step 14; and whether to support a MuJoCo export beyond the BAM export (step 8's export already writes a MuJoCo fragment, `servo_model_mujoco.xml`, for servobench's own model).

## 13. How to proceed

Development follows `docs/development-plan.md`, one step at a time. Each step ends with something that can be demonstrated and checked.

## 14. Relation to BAM (agreed by the owner 2026-12-06)

BAM (Better Actuator Models, <https://github.com/Rhoban/bam>, Apache-2.0, PyPI `better-actuator-models`) identifies servo actuators on a pendulum bench and ships friction models m1 to m6: Coulomb, Stribeck, load-dependent friction, and an electrical model with torque constant and winding resistance. It is described in M. Duclusaud, G. Passault, V. Padois and O. Ly, "Extended Friction Models for the Physics Simulation of Servo Actuators", ICRA 2025, pp. 12091–12097. The README and the docs credit BAM and cite this paper.

### Who owns what

| servobench owns | BAM owns |
|---|---|
| Safe acquisition: limits, rehearsal, safety monitor, cool-down, safe state | The friction models (m1 to m6) and the actuator controller models |
| Data quality and complete run records with their conditions (voltage, temperature, load, gains, firmware) | The simulator that replays a log through a model |
| Measured parameters with the conditions they were measured under, and a held-out verdict | The library of published parameters for other servos |
| Board-side safety, later (FOC stage) | |

### What was agreed

1. Users install one tool. BAM is an optional dependency, `servobench[bam]`, using only BAM's core package. It is not vendored and not forked. A fork is considered only if upstream stops being maintained or refuses a change that cannot be worked around.
2. servobench has its own small fit loop around BAM's importable pieces (`bam.model`, `bam.simulate.Simulator`, `bam.actuators`, `bam.testbench.Pendulum`), so a command, `fit-bam`, returns a verdict and numbers. It does not run BAM's `fit.py` as a subprocess. Changed 2026-12-06 with the owner: `fit-bam` is a separate offline command on BAM logs, not an option of `characterize`, and it searches by least squares from several starts instead of Optuna's CMA-ES, which ended in false minima on BAM-simulated logs (plan step B2); Optuna and cmaes are not dependencies.
3. `export-bam` converts servobench run records into BAM's raw log format.
4. A BAM acquisition set (BAM's trajectories at several position gains, written to volatile memory, and several loads) runs through the normal runner with rehearsal, limits and cool-down.
5. Step 12 compares, on held-out data from the real HD1910: servobench's own model, BAM fits, and the public HD1910 fits (Luwu's, which the Microduck training uses today, and JoyandAI's if the owner agrees), each replayed under its own published conditions. It is framed as an independent, condition-recorded check of the public fits. What was measured is reported; the comparison is not tuned. Added 2026-12-07 with the owner: besides the error within one condition, each model is also scored on a condition it was not fitted on (another load; for BAM's models, also another kp), because a model that only fits the condition it was measured under is not yet a model of the servo. No tolerance is set for these errors until the first real data is in.
6. Changes useful to BAM are prepared as upstream pull requests. Opening each one is outward-facing and needs the owner's go-ahead.

### Facts behind the decision

Read at BAM commit `279c482` (2026-11-23); checked again in this repository's session on 2026-12-06 by reading that commit's source.

- Raw log: one JSON per run with top-level `mass` (point mass at the tip, kg), `arm_mass` (uniform rod, kg), `length` (m), `kp` (the firmware P register value, an integer), `vin` (V), `motor`, `trajectory`, and `entries[]` of `timestamp` (s), `position` (rad), `speed` (rad/s), `load`, `input_volts`, `goal_position` (rad), `torque_enable`. Position zero is the arm hanging down. `bam.testbench.Pendulum` reads `mass`, `arm_mass` and `length`; inertia is `mass·L² + arm_mass·L²/3`.
- `bam/process.py` resamples a raw log to a fixed step (default 0.005 s) by linear interpolation. `Logs.make_batch` cuts every log to the shortest and takes the keys of the first log, so logs in one batch need the same keys and similar lengths. Validation holds out every log of one `kp`.
- `bam/fit.py` is a script with argparse at module level. It runs Optuna with the CMA-ES sampler (bipop restarts), 100,000 trials by default, and scores the mean absolute error of simulated against logged position. With `--eval` it loads `"params.json"` and ignores `--output`.
- `bam.model`, `bam.simulate`, `bam.actuators`, `bam.testbench` import only numpy (and BAM's own modules); the core package depends on numpy and colorama. Hardware drivers, Optuna, wandb and PyQt5 are in the `identification` extra.
- BAM requires Python `>=3.12,<3.13` (PyPI 1.0.3).
- The Feetech controller model, `STS3215Actuator`, models only the firmware's P loop (`error_gain` 0.166 and `max_pwm` 0.97, from oscilloscope measurements on STS3215) and a rate limit on the target. It has no position D term, no feedforward and no current limit.
- BAM's Feetech recorder (`bam/feetech/record.py`) has `--port` and `--id` options but opens `/dev/ttyACM0` and uses id 1 regardless, writes `load` and `temp` as 0, does not record `arm_mass` (which `Pendulum` requires), and has no limits or rehearsal. Its session script (`all_record.py`) runs `kp` 4, 8, 16 and 32 over five trajectories, one of which (`brutal`) no longer exists in `bam/trajectory.py`. The trajectories last 6 s; `lift_and_drop` moves to −90° and then drops the arm with torque off; `sin_sin` and `up_and_down` swing to about ±90°.
- BAM ships parameters for MX-64, MX-106, XL320, XL330, STS3215 (7.4 V), Waveshare ST3025 and eRob, not for the HD1910.

### What the Microduck training uses today, and a correction

The message that proposed this direction said Microduck's HD1910 values were borrowed from STS3215 identification and never measured on these servos. Reading the sources on 2026-12-06 gives a narrower picture, which the owner should know before calling step 12 "the first HD1910 identification":

- The Microduck rebuild's servo training audit (`microduck-hd1910/training-console/docs/Servo-training-audit.en.md`) says it uses LuwuDynamics' `1910_m6.json` through BAM's `STS3215Actuator` controller class, with firmware P 5 and 7.4 to 8.0 V. A related baseline (fanhao375/microduck-replica) says the same file is Luwu's published HD1910 M6 parameters, not identified by that project. How Luwu obtained them was not checked.
- The same audit lists public HD1910 fits from JoyandAI (`microduck_rl`, vendored BAM, `params/hd1910`, M1 to M6, a custom HD1910 actuator class with P and D conversion), measured at about 5 V with firmware P 32, and says they cannot simply be swapped in.
- So HD1910 parameters for BAM exist publicly. What servobench adds is a measurement whose conditions are recorded, taken through a safe acquisition path, and validated on held-out data against those existing sets. The licence of the Luwu and JoyandAI parameter files was not checked; rule 6 of the plan (nothing from `kissqy/Microduck-kissqy`) still applies, and those documents are pointers only.
- The same audit links an HD-1910-C001 specification (A/0, dated 2026-09-07) in JoyandAI's `OpenMicroDuck` repository. Whether it is Feetech's own document and whether it holds the register table was not checked; it may help with step 9.

### Upstream changes to prepare for BAM

Each is opened only with the owner's go-ahead.

1. `fit.py --eval` should load the file named by `--output`.
2. The fit as a callable function, not only a script.
3. A relaxed Python pin.
4. Later: an HD1910 actuator class and measured parameters with their conditions. JoyandAI's `microduck_rl` already has an HD1910 actuator class in its vendored BAM (P and D conversion, current and target-rate options; its D strength is marked unverified). Read it before proposing anything, and coordinate with JoyandAI or Rhoban rather than duplicating it. GitHub reports the `microduck_rl` repository as Apache-2.0 (checked 2026-12-06); the licence of the individual files is checked before any reuse.
