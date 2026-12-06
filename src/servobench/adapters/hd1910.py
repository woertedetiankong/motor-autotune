"""The HD1910's memory table: registers, their units, and a guard on every write (plan step 9).

Built only from ``docs/targets.md`` section 1.2, which is Feetech's HLS memory
table taken provisionally for the HD1910 (plan rule 8, agreed 2026-12-06):
Feetech has published no table for the HD-1910-C001. Every register here is
"HLS table, not confirmed on HD1910" (``Register.confirmed`` is False) until a
read-only readback on the owner's servo confirms it (step 10); when one is
confirmed, its row in ``docs/targets.md`` and its ``confirmed`` flag here change
together. ``tests/test_hd1910.py`` checks this map against that table.

Values. A register holds a count. ``decode`` turns its bytes into a count and
``encode`` the reverse: little-endian, and signed values in sign and magnitude
(the sign bit set means negative), as the table and Feetech's ``HLSCL.cpp``
say. ``to_si`` and ``from_si`` convert a count to and from the SI unit of the
register's dimension (``servobench.units``), or, for a register with no
dimension, to and from a pure number (the torque limit and load are fractions
of full scale). A position count is the register's own number, 0 to 4095 over
one turn; where the actuator's zero is, is the adapter's decision (step 10).
The angle conversions assume the angle-resolution register (30) is 1, its HLS
default; the adapter must read it and refuse otherwise.

Writes. ``write`` is the only way this package builds a packet that changes a
register, and it refuses, in this order:

1. a read-only register;
2. a value outside the register's range;
3. a persistent write (plan rule 2): any EEPROM register, which the servo keeps
   through a power cycle whenever its lock flag is 0, and writing 0 to the lock
   flag itself. It needs a ``PersistentWriteConfirmation`` for this register and
   value, which only a command run by a human may create; no command in the plan
   creates one;
4. a register not yet confirmed on the HD1910 (plan rule 8), whatever its area.

So in this step every write is refused. That is the intended state until step
10's readback confirms SRAM registers.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from enum import Enum

from servobench.adapters import feetech
from servobench.contract import (
    STANDARD_FAULT_CODES,
    ContractError,
    Fault,
    PersistentWriteConfirmation,
    PersistentWriteRefused,
)
from servobench.units import Dimension

SOURCE = "HLS table, not confirmed on HD1910"
COUNTS_PER_TURN = 4096
RAD_PER_COUNT = 2 * math.pi / COUNTS_PER_TURN  # "360° ÷ 4096 ≈ 0.0879°"
RAD_S_PER_SPEED_COUNT = 0.732 * 2 * math.pi / 60  # "0.732 RPM"
A_PER_CURRENT_COUNT = 6.5e-3  # "6.5 mA"
V_PER_COUNT = 0.1  # "0.1 V"
FRACTION_PER_COUNT = 1e-3  # "0.1 %"
RAD_S2_PER_ACCELERATION_COUNT = 8.79 * math.pi / 180  # "8.79°/秒²"
LOCK_FLAG = "lock_flag"
LOCK_OPEN = 0  # EEPROM writes are kept at power-off


class Area(Enum):
    READ_ONLY = "read-only"
    EEPROM = "EEPROM"  # kept through a power cycle while the lock flag is 0
    SRAM = "SRAM"  # takes effect at once, lost at power-off


class Encoding(Enum):
    UNSIGNED = "unsigned"
    SIGN15 = "sign at BIT15"  # sign and magnitude: BIT15 set is negative
    SIGN10 = "sign at BIT10"  # sign and magnitude: BIT10 set is negative

    @property
    def sign_bit(self) -> int | None:
        return {Encoding.SIGN15: 15, Encoding.SIGN10: 10}.get(self)


@dataclass(frozen=True)
class Register:
    name: str
    address: int
    size: int  # bytes
    area: Area
    encoding: Encoding = Encoding.UNSIGNED
    scale: float | None = None  # SI (or pure number) per count; None: a code, flag or gain
    dimension: Dimension | None = None  # None with a scale: a pure number
    minimum: int | None = None  # accepted counts, from the table
    maximum: int | None = None
    confirmed: bool = False  # True once a readback on the HD1910 confirms it (step 10)
    note: str = ""

    @property
    def unit(self) -> str:
        if self.scale is None:
            return "count"
        return "1" if self.dimension is None else self.dimension.si_unit

    @property
    def source(self) -> str:
        return "confirmed on HD1910" if self.confirmed else SOURCE

    @property
    def count_range(self) -> tuple[int, int]:
        """The counts the register's bytes and encoding can hold, narrowed by the table."""
        bits = 8 * self.size
        sign = self.encoding.sign_bit
        if sign is None:
            low, high = 0, (1 << bits) - 1
        else:
            low, high = -((1 << sign) - 1), (1 << sign) - 1
        if self.minimum is not None:
            low = max(low, self.minimum)
        if self.maximum is not None:
            high = min(high, self.maximum)
        return low, high


_A, _E = Area, Encoding
_ANGLE, _SPEED, _CURRENT = Dimension.ANGLE, Dimension.ANGULAR_VELOCITY, Dimension.CURRENT
_VOLT, _TEMP, _TIME = Dimension.VOLTAGE, Dimension.TEMPERATURE, Dimension.TIME
_R = Register

REGISTERS: tuple[Register, ...] = (
    _R("firmware_major", 0, 1, _A.READ_ONLY),
    _R("firmware_minor", 1, 1, _A.READ_ONLY),
    _R("byte_order", 2, 1, _A.READ_ONLY, note="0 means little-endian"),
    _R("servo_major", 3, 1, _A.READ_ONLY),
    _R("servo_minor", 4, 1, _A.READ_ONLY),
    _R("id", 5, 1, _A.EEPROM, minimum=0, maximum=253),
    _R("baud_rate", 6, 1, _A.EEPROM, minimum=0, maximum=7, note="a code, 0 is 1 Mbps"),
    _R("secondary_id", 7, 1, _A.EEPROM, minimum=0, maximum=253),
    _R("reply_level", 8, 1, _A.EEPROM, minimum=0, maximum=1),
    _R("min_angle_limit", 9, 2, _A.EEPROM, scale=RAD_PER_COUNT, dimension=_ANGLE, maximum=4094),
    _R("max_angle_limit", 11, 2, _A.EEPROM, scale=RAD_PER_COUNT, dimension=_ANGLE, maximum=4095),
    _R("max_temperature", 13, 1, _A.EEPROM, scale=1.0, dimension=_TEMP, maximum=100),
    _R("max_input_voltage", 14, 1, _A.EEPROM, scale=V_PER_COUNT, dimension=_VOLT, maximum=254),
    _R("min_input_voltage", 15, 1, _A.EEPROM, scale=V_PER_COUNT, dimension=_VOLT, maximum=254),
    _R("max_torque", 16, 2, _A.EEPROM, scale=FRACTION_PER_COUNT, maximum=1000),
    _R("phase", 18, 1, _A.EEPROM, note="bit field; do not change without a special need"),
    _R("unloading_conditions", 19, 1, _A.EEPROM, note="bit field"),
    _R("led_alarm_conditions", 20, 1, _A.EEPROM, note="bit field"),
    _R("position_p", 21, 1, _A.EEPROM, maximum=254),
    _R("position_d", 22, 1, _A.EEPROM, maximum=254),
    _R("position_i", 23, 1, _A.EEPROM, maximum=254),
    _R("min_starting_force", 24, 1, _A.EEPROM, scale=FRACTION_PER_COUNT, maximum=254),
    _R("integral_limit", 25, 1, _A.EEPROM, maximum=254),
    _R("positive_dead_band", 26, 1, _A.EEPROM, scale=RAD_PER_COUNT, dimension=_ANGLE, maximum=16),
    _R("negative_dead_band", 27, 1, _A.EEPROM, scale=RAD_PER_COUNT, dimension=_ANGLE, maximum=16),
    _R(
        "protection_current",
        28,
        2,
        _A.EEPROM,
        scale=A_PER_CURRENT_COUNT,
        dimension=_CURRENT,
        maximum=2047,
    ),
    _R("angle_resolution", 30, 1, _A.EEPROM, minimum=1, maximum=128),
    _R(
        "position_offset",
        31,
        2,
        _A.EEPROM,
        _E.SIGN15,
        scale=RAD_PER_COUNT,
        dimension=_ANGLE,
        minimum=-4095,
        maximum=4095,
    ),
    _R("operating_mode", 33, 1, _A.EEPROM, minimum=0, maximum=3, note="0 position servo"),
    _R("current_loop_p", 34, 1, _A.EEPROM),
    _R("current_loop_i", 35, 1, _A.EEPROM),
    _R("speed_loop_p", 37, 1, _A.EEPROM, maximum=254),
    _R("overcurrent_time", 38, 1, _A.EEPROM, scale=0.01, dimension=_TIME, maximum=254),
    _R("speed_loop_i", 39, 1, _A.EEPROM, maximum=254),
    _R("torque_switch", 40, 1, _A.SRAM, minimum=0, maximum=2, note="0 off, 1 on, 2 damping"),
    _R("acceleration", 41, 1, _A.SRAM, maximum=254, note="8.79 deg/s^2 per count; 0 maximum"),
    _R("goal_position", 42, 2, _A.SRAM, _E.SIGN15, scale=RAD_PER_COUNT, dimension=_ANGLE),
    _R(
        "goal_current",
        44,
        2,
        _A.SRAM,
        _E.SIGN15,
        scale=A_PER_CURRENT_COUNT,
        dimension=_CURRENT,
        minimum=-2047,
        maximum=2047,
        note="in mode 3 a PWM duty with its sign at BIT10 instead",
    ),
    _R("running_speed", 46, 2, _A.SRAM, _E.SIGN15, scale=RAD_S_PER_SPEED_COUNT, dimension=_SPEED),
    _R("torque_limit", 48, 2, _A.SRAM, scale=FRACTION_PER_COUNT, minimum=0, maximum=1000),
    _R("kp", 50, 1, _A.SRAM, maximum=254, note="position loop P (1/8); law not given"),
    _R("kd", 51, 1, _A.SRAM, maximum=254, note="position loop D (1/4)"),
    _R("ki", 52, 1, _A.SRAM, maximum=254),
    _R(LOCK_FLAG, 55, 1, _A.SRAM, minimum=0, maximum=1, note="0 keeps EEPROM writes"),
    _R("present_position", 56, 2, _A.READ_ONLY, _E.SIGN15, scale=RAD_PER_COUNT, dimension=_ANGLE),
    _R(
        "present_speed",
        58,
        2,
        _A.READ_ONLY,
        _E.SIGN15,
        scale=RAD_S_PER_SPEED_COUNT,
        dimension=_SPEED,
    ),
    _R("present_load", 60, 2, _A.READ_ONLY, _E.SIGN10, scale=FRACTION_PER_COUNT),
    _R("present_voltage", 62, 1, _A.READ_ONLY, scale=V_PER_COUNT, dimension=_VOLT),
    _R("present_temperature", 63, 1, _A.READ_ONLY, scale=1.0, dimension=_TEMP),
    _R("reg_write_flag", 64, 1, _A.READ_ONLY),
    _R("servo_status", 65, 1, _A.READ_ONLY, note="bit field, see status_faults"),
    _R("moving_flags", 66, 1, _A.READ_ONLY, note="bit field"),
    _R(
        "goal_position_in_use",
        67,
        2,
        _A.READ_ONLY,
        _E.SIGN15,
        scale=RAD_PER_COUNT,
        dimension=_ANGLE,
    ),
    _R(
        "present_current",
        69,
        2,
        _A.READ_ONLY,
        _E.SIGN15,
        scale=A_PER_CURRENT_COUNT,
        dimension=_CURRENT,
    ),
    _R("current_offset", 73, 2, _A.READ_ONLY),
    *(
        _R(name, address, 1, _A.READ_ONLY)
        for address, name in enumerate(
            (
                "factory_vfk",
                "factory_vkgi",
                "factory_pfk",
                "factory_moving_speed_threshold",
                "factory_dts",
                "factory_efk",
                "factory_vk",
                "factory_max_speed_limit",
                "factory_acceleration_limit",
                "factory_acceleration_multiple",
            ),
            start=77,
        )
    ),
)

BY_NAME: dict[str, Register] = {r.name: r for r in REGISTERS}
BY_ADDRESS: dict[int, Register] = {r.address: r for r in REGISTERS}

# Bits of the servo status register (65), from the HLS table's section 3.2. That the
# reply frame's status byte uses the same bits is assumed, not confirmed.
STATUS_BITS: dict[int, tuple[str, str]] = {
    0: ("hd1910:voltage", "the supply voltage is outside the servo's voltage limits"),
    1: ("sensor", STANDARD_FAULT_CODES["sensor"] + " (magnetic encoder)"),
    2: ("overheat", STANDARD_FAULT_CODES["overheat"]),
    3: ("overload", STANDARD_FAULT_CODES["overload"] + " (current)"),
}


class RegisterNotConfirmed(ContractError):
    """A write to a register not yet confirmed on the HD1910 (plan rule 8)."""


def register(name: str) -> Register:
    try:
        return BY_NAME[name]
    except KeyError:
        raise ContractError(f"the HD1910 map has no register {name!r}") from None


def decode(reg: Register, data: bytes) -> int:
    """The count held in a register's bytes (little-endian; sign and magnitude where signed)."""
    if len(data) != reg.size:
        raise ValueError(f"{reg.name} is {reg.size} bytes, got {len(data)}")
    raw = int.from_bytes(data, "little")
    sign = reg.encoding.sign_bit
    if sign is None:
        return raw
    magnitude = raw & ((1 << sign) - 1)
    return -magnitude if raw >> sign & 1 else magnitude


def encode(reg: Register, count: int) -> bytes:
    """The bytes for a count, refused outside the register's range."""
    if isinstance(count, bool) or not isinstance(count, int):
        raise ContractError(f"{reg.name}: {count!r} is not a whole number of counts")
    low, high = reg.count_range
    if not low <= count <= high:
        raise ContractError(f"{reg.name}: {count} counts is outside {low} to {high}")
    sign = reg.encoding.sign_bit
    raw = count if sign is None or count >= 0 else (1 << sign) | -count
    return raw.to_bytes(reg.size, "little")


def to_si(reg: Register, count: int) -> float:
    """A count in the register's SI unit (``Register.unit``)."""
    if reg.scale is None:
        raise ContractError(f"{reg.name} is a code, flag or gain; it has no unit to convert to")
    return count * reg.scale


def from_si(reg: Register, value: float) -> int:
    """The nearest count to a value in the register's SI unit, refused outside its range."""
    if reg.scale is None:
        raise ContractError(f"{reg.name} is a code, flag or gain; it has no unit to convert from")
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ContractError(f"{reg.name} must be a finite number in {reg.unit}, got {value!r}")
    count = round(value / reg.scale)
    low, high = reg.count_range
    if not low <= count <= high:
        raise ContractError(
            f"{reg.name} = {value!r} {reg.unit} is outside {low * reg.scale:.6g} to"
            f" {high * reg.scale:.6g} {reg.unit}"
        )
    return count


def is_persistent_write(reg: Register, count: int) -> bool:
    """Whether writing ``count`` may change what the servo keeps through a power cycle."""
    return reg.area is Area.EEPROM or (reg.name == LOCK_FLAG and count == LOCK_OPEN)


def write(
    servo_id: int,
    name: str,
    count: int,
    *,
    confirmation: PersistentWriteConfirmation | None = None,
) -> bytes:
    """The WRITE packet for one register, after the guard (module docstring) lets it through."""
    reg = register(name)
    if reg.area is Area.READ_ONLY:
        raise ContractError(f"{name} (address {reg.address}) is read-only")
    data = encode(reg, count)
    if is_persistent_write(reg, count) and (
        confirmation is None or confirmation.parameter != name or confirmation.value != count
    ):
        what = (
            "opens the lock that makes EEPROM writes permanent"
            if reg.area is Area.SRAM
            else "is stored in EEPROM, which the servo keeps through a power cycle"
        )
        raise PersistentWriteRefused(
            f"{name} (address {reg.address}) {what}; writing it needs a human's confirmation"
            " of this exact register and value (plan rule 2)"
        )
    if not reg.confirmed:
        raise RegisterNotConfirmed(
            f"{name} (address {reg.address}) comes from the {SOURCE}; nothing is written to a"
            " register before a readback on the owner's servo confirms it (plan rule 8)"
        )
    return feetech.write(servo_id, reg.address, data)


def read(servo_id: int, first: str, last: str | None = None) -> tuple[bytes, int, int]:
    """The READ packet for registers ``first`` to ``last``, its start address and its length."""
    start = register(first)
    end = register(last or first)
    if end.address < start.address:
        raise ContractError(f"{last} comes before {first} in the memory table")
    length = end.address + end.size - start.address
    return feetech.read(servo_id, start.address, length), start.address, length


def decode_block(start: int, data: bytes) -> dict[str, int]:
    """The count of every register lying wholly inside ``data``, read from address ``start``."""
    out = {}
    for reg in REGISTERS:
        offset = reg.address - start
        if 0 <= offset and offset + reg.size <= len(data):
            out[reg.name] = decode(reg, data[offset : offset + reg.size])
    return out


def status_faults(status: int) -> tuple[Fault, ...]:
    """Every set bit of a status byte, as a fault; a bit the table does not define is named too."""
    faults = []
    for bit in range(8):
        if status >> bit & 1:
            code, description = STATUS_BITS.get(
                bit,
                (f"hd1910:bit{bit}", f"status bit {bit} is set; the HLS table does not define it"),
            )
            faults.append(Fault(code=code, description=description))
    return tuple(faults)
