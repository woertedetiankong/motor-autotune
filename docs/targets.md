# Hardware and software targets

Facts about the hardware the tool is built against, with how sure each one is. Update this file whenever a fact is confirmed or corrected. Recorded 2026-11-15.

Confidence labels: **confirmed** means read from the primary source; **reported** means from a retailer or third-party page; **provisional** means taken, under plan rule 8, from a Feetech document for another series and not yet confirmed on this servo; **unknown** means not found yet.

## 1. Feetech HD1910 smart servo (servo stage)

The first real target. Model string in the shopping list: `HD-1910-C001`.

| Fact | Value | Confidence |
|---|---|---|
| Type | Coreless motor, metal gears, dual shaft, serial-bus servo | reported |
| Bus | Half-duplex asynchronous serial at TTL level, one signal wire | reported |
| IDs and baud rate | IDs 0 to 253; 38,400 bps to 1 Mbps | reported |
| Position range | 0 to 4095 steps over 360 degrees, 2048 at centre | reported |
| Supply voltage | Rated input 4 V to 8.4 V (model page). Feetech's wiki summary for the model says 5 to 8.4 V | confirmed (model page); the two Feetech pages differ |
| Torque | Peak stall 9 kg·cm (0.883 N m) at 4.8 V; rated load 2.2 kg·cm (0.216 N m) at 4.8 V. Feetech's wiki summary says 10 kg·cm at 6 V | confirmed (model page) |
| Currents | Stall 1.2 A at 4.8 V; rated 500 mA at 4.8 V; no load at most 160 mA at 4.8 V | confirmed (model page) |
| Torque constant | "KT 7.5 kg·cm/A" (0.736 N m/A at the output; conditions not stated) | confirmed (model page) |
| No-load speed | 0.137 s per 60° (73 RPM) at 4.8 V | confirmed (model page) |
| Gearbox | Metal gears, ratio 1/320, backlash at most 0.5°, ball bearings, no mechanical limit | confirmed (model page) |
| Position | 0 to 4095 over 360°, 0.088° (360°/4096) per step, 2048 at neutral, clockwise from 0 to 4095; magnetic encoder ("磁编码" in the product name) | confirmed (model page) |
| Feedback | Load, position, speed, input voltage, current, temperature | confirmed (model page) |
| Modes | Mode 0 angle servo (the default), mode 1 constant speed, mode 2 constant current; multi-turn ±7 turns, turn count lost at power-off; constant torque output by writing the target torque at address 44 | confirmed (model page). A third-party readback (JoyandAI `microduck_rl`, not checked) reported mode 4; the readback in step 10 settles it |
| Mass, size, temperatures | 21 ± 2 g; 34 × 20 × 23 mm; operating −20 °C to 60 °C, storage −30 °C to 80 °C | confirmed (model page) |
| Register table (addresses, sizes, units, which are persistent) | Feetech has published none for the HD1910: its wiki lists the model's memory table as "待补充" (still to be supplied) and says the SDK class (SCSCL, SMS_STS or HLSCL) for the model is not confirmed. Provisional source (plan rule 8, agreed 2026-12-06): Feetech's HLS memory table, section 1.2 below, each register "HLS table, not confirmed on HD1910" until a readback on the owner's servo confirms it. The owner is asking Feetech for the real table | provisional |
| Which Feetech protocol family and memory-table revision it follows | The FT-SCS protocol (section 1.1), which all of Feetech's SCS, STS, SMS and HLS series share. Memory table: HLS, provisionally, because the model is a magnetic-encoder servo and HLS is Feetech's magnetic-encoder series; not confirmed by Feetech | protocol confirmed for the family; memory table provisional |
| Whether position gains can be written to volatile memory | Yes in the HLS table: Kp, Kd and Ki at 50 to 52 are SRAM. Which EEPROM value each gets at power-up is not settled: rows 21 to 23 say they are copied to 50 to 52, but row 50 gives its initial value as 21 or 37 (speed-loop P) and row 52 as 39 (speed-loop I), which suggests it depends on the mode. Reading 50 to 52 after power-up in step 10 settles it for mode 0 | provisional (HLS table); power-up source **unknown** |
| Built-in protections and their registers (angle limits, torque limit, temperature, voltage) | In the HLS table: angle limits 9 and 11, maximum temperature 13, voltage limits 14 and 15, maximum torque 16 (copied to 48 at power-up), protection current 28 (copied to 44) with time 38, and which ones cut the output, 19. Their HD1910 values are unknown until read | provisional (HLS table) |
| Achievable polling rate and timing jitter through the USB adapter | | **unknown**; measured in plan step 10 |

Do not write register addresses into code from memory or from another Feetech model. They come from Feetech's datasheet and register table for this exact model, which the owner will place in `docs/reference/`.

Sources for the confirmed and provisional rows, read 2026-12-06:

- Feetech's model page for the HD-1910-C001: <https://www.feetechrc.com/510257>. It offers a detailed specification and drawings for download; neither was fetched.
- Feetech's own wiki, linked from <https://www.feetech.cn/>: <https://ftservo.github.io/ftservo-wiki/>, source <https://github.com/ftservo/ftservo-wiki> at commit `5637b79` (2026-11-01). Pages: the HD-1910-C001 model pages (`products/models/hd-1910-c001/`), "磁编码 HLS 舵机 - 内存表解析" (`reference/parameter/memory-hls/`) and "FT-SCS 自定义协议" (`reference/protocol/ft-scs/`), which says it transcribes Feetech's official "舵机SCS通信协议". doc.feetech.cn, the site plan rule 8 names, could not be reached over HTTPS from this machine; the wiki was used instead and the two were not compared.
- Feetech's "磁编码HLS舵机内存表手册" on doc.feetech.cn, the site plan rule 8 names: <http://doc.feetech.cn/#/f?q=250689e628d7> (code FT-HLS-emanual, model FT-HLS, version 272, last modified 2026-11-04). Fetched 2026-12-06 over plain HTTP from the page's own data endpoint, because the page is rendered by script. The page text is kept unchanged in `docs/reference/feetech-hls-memory-table.md` (SHA-256 `d0cd2d7f0dd0b6973689be4061f30d2e2ac371de5bbf3a4ec007ba6da43f1588`). It does not name the HD1910. Compared row by row with the wiki's HLS page and section 1.2 on 2026-12-06: addresses, sizes, areas, units, sign bits, defaults, the lock flag and the status bits agree. Two differences: the acceleration unit (row 41) and where Kp and Ki get their power-up values (rows 50 and 52); both are noted where they apply.
- Feetech's SDK, <https://github.com/ftservo/FTServo_Arduino> (MIT) at commit `64922cd`, `src/HLSCL.h` and `src/HLSCL.cpp`: read only to cross-check addresses, byte order and sign bits; nothing copied.

Sources for the reported rows:

- <https://openelab.io/products/feetech-hd1910-microduck-coreless-servo>
- <https://openelab.io/fr/blogs/learn/microduck-servo-choice-feetech-hd-1910-c001-diy-biped>
- <https://aifitlab.com/products/feetech-hd1910-servo-motor>

### 1.1 Protocol: FT-SCS

From Feetech's protocol page (above). It is the same for every Feetech series; only the memory table differs.

| Fact | Value |
|---|---|
| Serial format | 8 data bits, no parity, 1 stop bit; half duplex; question and answer, the controller asks and the servo replies |
| HLS defaults | 1 Mbps, ID 1 (HLS table; provisional for the HD1910) |
| Instruction frame | `FF FF`, ID, length, instruction, parameters, checksum. Length = number of parameters + 2 |
| Reply frame | `FF FF`, ID, length, status byte, parameters, checksum. Status 0 means no error |
| Checksum | The bitwise NOT of the low byte of the sum of ID, length, instruction (or status) and parameters |
| IDs | 0 to 253 (0x00 to 0xFD); 254 (0xFE) is broadcast: every servo acts, and none replies except to PING |
| Byte order of 2-byte values | Low byte first for magnetic-encoder servos, high byte first for potentiometer servos. The HLS table says low byte first |
| Instructions | PING 0x01, READ 0x02, WRITE 0x03, REG WRITE 0x04, ACTION 0x05, SYNC READ 0x82, SYNC WRITE 0x83; also RESET 0x0A, position calibration 0x0B, parameter restore 0x06, parameter backup 0x09, restart 0x08 |
| SYNC READ | Every servo named replies with its own frame, in the order of the IDs in the request; "open on some serial bus servos only" |
| Status byte bits | The protocol page refers to the model's memory table. The HLS table's servo-status register (65) has BIT0 voltage, BIT1 magnetic encoder, BIT2 temperature, BIT3 current, BIT4 to BIT7 undefined. That the reply's status byte uses the same bits is an assumption, unconfirmed |

servobench encodes only PING, READ, WRITE, REG WRITE, ACTION, SYNC READ and SYNC WRITE. It never sends RESET (rule 4: it may clear a device state), position calibration (it writes the persistent offset at 31), parameter restore or backup (persistent), or restart.

### 1.2 Register map, provisional: Feetech's HLS table

Source: Feetech's HLS memory table, as given in the wiki and on doc.feetech.cn (copy in `docs/reference/feetech-hls-memory-table.md`); the two agree except where a row says so. Every row is "HLS table, not confirmed on HD1910" until a read-only readback on the owner's servo confirms it (step 10, plan rule 8). Nothing is written to a register before that, and then only to SRAM.

Areas: **EEPROM** (5 to 39) keeps a written value through a power cycle only while the lock flag (55) is 0; with it at 1 (its default) a write takes effect but is lost at power-off. servobench treats every EEPROM register, and writing 0 to the lock flag, as a persistent write (plan rule 2). **SRAM** (40 to 55) takes effect at once and is lost at power-off. **Read-only**: version (0 to 4), feedback (56 to 76), factory (77 to 86).

Signed values are sign and magnitude, not two's complement: the sign bit set means negative, the other bits are the magnitude. Feetech's `HLSCL.cpp` decodes them the same way.

| Address | Name (table) | Bytes | Area | Unit per count | Encoding | Notes |
|---|---|---|---|---|---|---|
| 0 | firmware major version | 1 | read-only | | unsigned | HLS default 3 |
| 1 | firmware minor version | 1 | read-only | | unsigned | HLS range 40 to 59 |
| 2 | END (byte order) | 1 | read-only | | unsigned | 0 means little-endian |
| 3 | servo major version | 1 | read-only | | unsigned | HLS default 10 |
| 4 | servo minor version | 1 | read-only | | unsigned | |
| 5 | ID | 1 | EEPROM | | unsigned | 0 to 253 |
| 6 | baud rate | 1 | EEPROM | | code | 0 to 7: 1,000,000; 500,000; 250,000; 128,000; 115,200; 76,800; 57,600; 38,400 bps |
| 7 | secondary ID | 1 | EEPROM | | unsigned | used by write instructions only |
| 8 | reply level | 1 | EEPROM | | code | 0: reply only to READ and PING; 1: reply to all |
| 9 | minimum angle limit | 2 | EEPROM | 360°/4096 | unsigned | 9 = 11 = 0 is multi-turn mode |
| 11 | maximum angle limit | 2 | EEPROM | 360°/4096 | unsigned | HLS default 4095 |
| 13 | maximum temperature | 1 | EEPROM | 1 °C | unsigned | HLS default 70 |
| 14 | maximum input voltage | 1 | EEPROM | 0.1 V | unsigned | |
| 15 | minimum input voltage | 1 | EEPROM | 0.1 V | unsigned | HLS default 40 (4.0 V) |
| 16 | maximum torque | 2 | EEPROM | 0.1 % | unsigned | 0 to 1000; copied to 48 at power-up; HLS default 980 |
| 18 | phase | 1 | EEPROM | | bit field | "do not change without a special need"; BIT0 encoder chip (0 AS5600, 1 MT6701; firmware 3.44 and later), BIT1 current feedback direction, BIT2 drive bridge direction, BIT4 single-turn or full-angle feedback, BIT5 separate or integrated H bridge, BIT6 PWM frequency (0: 24 kHz, 1: 16 kHz), BIT7 position feedback direction. Read only, never written |
| 19 | unloading conditions | 1 | EEPROM | | bit field | BIT0 voltage, BIT1 magnetic encoder, BIT2 overheat, BIT3 overcurrent: 1 cuts the output |
| 20 | LED alarm conditions | 1 | EEPROM | | bit field | same bits as 19 |
| 21 | position P | 1 | EEPROM | | unsigned | copied to 50 at power-up |
| 22 | position D | 1 | EEPROM | | unsigned | copied to 51 at power-up |
| 23 | position I | 1 | EEPROM | | unsigned | copied to 52 at power-up |
| 24 | minimum starting force | 1 | EEPROM | 0.1 % | unsigned | |
| 25 | integral limit | 1 | EEPROM | | unsigned | maximum integral = 4 × this; 0 turns the limit off; modes 0 and 4 ("mode 4 is custom, on special models only") |
| 26 | positive dead band | 1 | EEPROM | 360°/4096 | unsigned | 0 to 16 |
| 27 | negative dead band | 1 | EEPROM | 360°/4096 | unsigned | 0 to 16 |
| 28 | protection current | 2 | EEPROM | 6.5 mA | unsigned | 0 to 2047; copied to 44 at power-up |
| 30 | angle resolution | 1 | EEPROM | | unsigned | K: one count is K × 360°/4096. servobench's conversions assume K = 1, to be checked by readback |
| 31 | position offset | 2 | EEPROM | 360°/4096 | sign at BIT15 | written by position calibration |
| 33 | operating mode | 1 | EEPROM | | code | 0 position servo, 1 constant speed, 2 constant current, 3 open-loop PWM |
| 34 | current loop P | 1 | EEPROM | | unsigned | |
| 35 | current loop I | 1 | EEPROM | | unsigned | |
| 37 | speed loop P | 1 | EEPROM | | unsigned | mode 1 |
| 38 | overcurrent protection time | 1 | EEPROM | 10 ms | unsigned | HLS default 200 (2 s) |
| 39 | speed loop I | 1 | EEPROM | | unsigned | mode 1 |
| 40 | torque switch | 1 | SRAM | | code | 0 off, 1 on, 2 damping. Writing 42 sets it to 1 |
| 41 | acceleration | 1 | SRAM | 8.79°/s² | unsigned | 0 means the maximum. The sources disagree: the wiki says 8.79°/s², doc.feetech.cn 8.7°/s². 100 × 360°/4096 = 8.79°/s², so 8.7 looks truncated, but neither source gives that rule. servobench uses 8.79°/s² until a measured ramp settles it |
| 42 | goal position | 2 | SRAM | 360°/4096 | sign at BIT15 | |
| 44 | goal current | 2 | SRAM | 6.5 mA | sign at BIT15 | current limit in modes 0 to 2; sign used in mode 2; in mode 3 a PWM duty in 0.1 % with the sign at BIT10 |
| 46 | running speed | 2 | SRAM | 0.732 RPM | sign at BIT15 | maximum speed; 0 stops; sign used in mode 1 |
| 48 | torque limit | 2 | SRAM | 0.1 % | unsigned | 0 to 1000 |
| 50 | Kp | 1 | SRAM | | unsigned | "position loop proportional gain (1/8)"; the control law is not given. Speed-loop P in mode 1. Initial value: 21, or 37 in mode 1, by doc.feetech.cn |
| 51 | Kd | 1 | SRAM | | unsigned | "position loop derivative gain (1/4)" |
| 52 | Ki | 1 | SRAM | | unsigned | speed loop in mode 1; no effect in mode 0. doc.feetech.cn gives its initial value as 39, while row 23 says 23 is copied here |
| 55 | lock flag | 1 | SRAM | | code | 0: EEPROM writes are kept at power-off; 1 (default): they are not |
| 56 | present position | 2 | read-only | 360°/4096 | sign at BIT15 | |
| 58 | present speed | 2 | read-only | 0.732 RPM | sign at BIT15 | |
| 60 | present load | 2 | read-only | 0.1 % | sign at BIT10 | the drive voltage duty cycle |
| 62 | present voltage | 1 | read-only | 0.1 V | unsigned | |
| 63 | present temperature | 1 | read-only | 1 °C | unsigned | |
| 64 | REG WRITE flag | 1 | read-only | | flag | |
| 65 | servo status | 1 | read-only | | bit field | BIT0 voltage, BIT1 magnetic encoder, BIT2 temperature, BIT3 current |
| 66 | moving flags | 1 | read-only | | bit field | BIT0 above the moving-speed threshold, BIT1 moving and not yet at the goal |
| 67 | goal position in use | 2 | read-only | 360°/4096 | sign at BIT15 | |
| 69 | present current | 2 | read-only | 6.5 mA | sign at BIT15 | motor phase current |
| 73 | current offset | 2 | read-only | | unsigned | current zero offset |
| 77 to 86 | factory parameters | 1 each | read-only | | | vFk, vKgI, pFk, moving-speed threshold, DTs, eFk, Vk, maximum speed limit, acceleration limit, acceleration multiple |

Addresses 17, 29, 32, 36, 43, 45, 47, 49, 53, 54, 57, 59, 61, 68, 70 to 72, 74 to 76 are the second bytes of 2-byte registers or undefined.

Not settled by the HLS table and the readbacks, and still **unknown** (plan rule 8): the control law and gain scaling of the position loop (the table's "1/8" and "1/4" are not a law), mode 4, the behaviour on lost communication, the acceleration unit (8.79°/s² or 8.7°/s², row 41), which EEPROM values Kp and Ki take at power-up (rows 50 and 52), and which registers mean something different on the HD1910. "0.732 RPM" per speed count is about 50 counts per second (50 × 360°/4096 per s = 0.7324 RPM); servobench uses the table's 0.732 RPM.

### Bench rig

The first experiments run on one spare servo on the bench, not on the robot.

| Item | Value |
|---|---|
| Servo | One spare HD1910 |
| Bus adapter | Feetech URT2 debug board (USB to servo bus), from the Microduck shopping list |
| Power | Bench supply with a current limit preferred; value to be filled in by the owner |
| Load | A small pendulum arm of known mass and length; values to be filled in by the owner |
| Serial port name on the development machine | to be filled in by the owner |
| Servo ID and baud rate | to be filled in by the owner |

A known load is required. Without one, the measurements cannot separate the servo's inertia from its torque.

## 2. Microduck rebuild (servo stage, later steps)

The owner is rebuilding Microduck from <https://github.com/kissqy/Microduck-kissqy>.

| Fact | Value | Confidence |
|---|---|---|
| Servos | 15 × Feetech HD1910 | confirmed from the repository's shopping list |
| Computer | Radxa ZERO 3W | confirmed from the shopping list |
| Boards | Custom HAT, IMU board, and HUB V3 with a 1000 µF buffer capacitor | confirmed from the shopping list |
| Battery | NP-F550 pack, 2200 mAh | confirmed from the shopping list |
| Control | A walking policy run at 50 Hz on the robot | reported for the official Microduck |
| State | The author reports walking, sitting, standing and kicking, using preinstalled motion models | reported by the repository's readme |

### Licence boundary

The repository's index licence says its author's original software, tools and board designs are for personal, non-commercial use, and that commercial or organisational use needs written permission. Some parts keep Apache-2.0 from Pollen Robotics, and some printed parts are CC BY-NC-SA 4.0.

Consequences for this project:

- The owner may build the robot for personal use.
- No code, schema, register table or file from that repository is copied into this project.
- The tool speaks to the servo through Feetech's own documented protocol.
- On the assembled robot the robot's own computer owns the servo bus. The tool only reads there, and only when the robot's software is not driving the bus.

## 3. ServoHub firmware (FOC stage)

The owner's motor-control firmware: <https://github.com/magic-alt/servohub>, MIT licence. The findings below come from reading the repository's structure, readmes and headers at the commit dated 2026-09-12. Nothing was built or run.

| The tool needs | ServoHub has | Gap or caution |
|---|---|---|
| A simulator | `SIL_project/`: the real control code runs on a PC against a simulated motor and talks MAVLink over ZMQ | Not built or run yet |
| High-rate capture | `common/software_scope/` (8 channels, 32,000-sample buffer, triggers) and `service/factory/trace/` (recorder called from the current-loop interrupt, 1024 samples by default) | The factory readme says the trace hook is not yet wired into the control loop and its CANopen objects are not yet in the object dictionary |
| A contract | `contract/schema/`: parameters, signals, units, diagnostics and capabilities, checked in CI | Velocity, acceleration and torque units are marked "not yet verified"; fault entries are marked not firmware-verified |
| Identification | `app/Identify/`: modes for direction, electrical angle, pole pairs, electrical and mechanical parameters, and one more (`tq_fc`) | Purposes inferred from file names |
| Board-side protection | Over-current, over-voltage, over-speed, over-temperature, software position limits; a CAN-timeout fault is listed | Behaviour on lost communication not checked |
| A host protocol | MAVLink, CANopen with CiA 402, EtherCAT | The contract notes say the MAVLink source dialect file is missing and regeneration is blocked. A Python host needs that file. |

Other facts:

- Target microcontroller is an STM32H743 (`embedded_project/Y01/`).
- Control models are in Simulink (`simulink_project/`), including position, speed and current loops, a notch filter, and an impedance-style mode.
- The repository refers to a separate host program, `servo_host`, which is not public. What it already does is an open question for the owner.
- The repository is labelled a fork of `servo_hub`. The owner should confirm they are free to build a public project on the upstream.

## 4. Simulated servo (all stages)

The simulated actuator is a target in its own right. It is described in `docs/development-plan.md`, step 3.

## 5. Related project that is not a target

`octos` (<https://github.com/octos-org/octos>) is an agent harness written in Rust. It runs agents; it does not touch hardware. It could host this tool the way Claude Code and Codex do. This project does not build a harness.
