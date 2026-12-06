"""The HD1910 register map: built from docs/targets.md, converted both ways, writes guarded."""

from __future__ import annotations

import math
import re
from pathlib import Path

import pytest

from servobench.adapters import feetech, hd1910
from servobench.adapters.hd1910 import Area, Encoding, RegisterNotConfirmed
from servobench.contract import ContractError, PersistentWriteConfirmation, PersistentWriteRefused

TARGETS = Path(__file__).resolve().parents[1] / "docs" / "targets.md"


def table_rows() -> dict[int, dict[str, str]]:
    """Section 1.2 of docs/targets.md, keyed by address."""
    text = TARGETS.read_text(encoding="utf-8")
    section = text.split("### 1.2 Register map", 1)[1].split("\n### ", 1)[0]
    rows = {}
    for line in section.splitlines():
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if len(cells) == 7 and re.fullmatch(r"\d+", cells[0]):
            rows[int(cells[0])] = dict(
                zip(
                    ("address", "name", "bytes", "area", "unit", "encoding", "notes"),
                    cells,
                    strict=True,
                )
            )
    return rows


def test_the_map_is_the_table_in_targets():
    rows = table_rows()
    factory = range(77, 87)  # one row, "77 to 86", in the table
    assert set(rows) | set(factory) == set(hd1910.BY_ADDRESS)
    for address, row in rows.items():
        reg = hd1910.BY_ADDRESS[address]
        assert int(row["bytes"]) == reg.size, reg.name
        assert row["area"] == reg.area.value, reg.name
        expected = {"sign at BIT15": Encoding.SIGN15, "sign at BIT10": Encoding.SIGN10}
        assert expected.get(row["encoding"], Encoding.UNSIGNED) is reg.encoding, reg.name
        # A register with a unit in the table has a scale here, and the reverse.
        assert bool(row["unit"]) == (reg.scale is not None) or reg.name == "acceleration", reg.name


def test_every_register_is_marked_provisional():
    assert all(not reg.confirmed for reg in hd1910.REGISTERS)
    assert all(reg.source == "HLS table, not confirmed on HD1910" for reg in hd1910.REGISTERS)
    assert "not confirmed on HD1910" in TARGETS.read_text(encoding="utf-8")


def test_registers_do_not_overlap():
    taken: dict[int, str] = {}
    for reg in hd1910.REGISTERS:
        for address in range(reg.address, reg.address + reg.size):
            assert address not in taken, (reg.name, taken.get(address))
            taken[address] = reg.name


# (register, count, value in its SI unit or as a pure number). Each pair is
# checked both ways: count to value, value to count, and through the bytes.
SIGNALS = [
    ("present_position", 1024, math.pi / 2),  # "90° 正好 1024 格"
    ("present_position", 4095, 4095 * 2 * math.pi / 4096),
    ("present_position", -1024, -math.pi / 2),
    ("present_speed", 100, 100 * 0.732 * 2 * math.pi / 60),  # "100 × 0.732 RPM ≈ 73 RPM"
    ("present_speed", -100, -100 * 0.732 * 2 * math.pi / 60),
    ("present_load", 1000, 1.0),
    ("present_load", -500, -0.5),
    ("present_voltage", 74, 7.4),
    ("present_voltage", 121, 12.1),  # 0x79 in the protocol page's sync read
    ("present_temperature", 30, 30.0),
    ("present_current", 100, 0.65),
    ("present_current", -2047, -2047 * 6.5e-3),
    ("goal_position", 2048, math.pi),
    ("goal_position", -200, -200 * 2 * math.pi / 4096),
    ("goal_current", 300, 1.95),
    ("goal_current", -300, -1.95),
    ("running_speed", 1000, 1000 * 0.732 * 2 * math.pi / 60),
    ("torque_limit", 300, 0.3),  # "转矩限制降到 30%: 300"
    ("max_temperature", 70, 70.0),
    ("min_input_voltage", 40, 4.0),  # "15 号默认 40 即 4.0 V"
    ("protection_current", 2047, 2047 * 6.5e-3),
    ("overcurrent_time", 200, 2.0),  # "默认 200 = 2 秒"
    ("position_offset", -4095, -4095 * 2 * math.pi / 4096),
]


@pytest.mark.parametrize(("name", "count", "value"), SIGNALS)
def test_conversion_both_ways(name, count, value):
    reg = hd1910.register(name)
    assert hd1910.to_si(reg, count) == pytest.approx(value, rel=1e-12)
    assert hd1910.from_si(reg, value) == count
    assert hd1910.decode(reg, hd1910.encode(reg, count)) == count


def test_every_register_with_a_unit_round_trips_over_its_whole_range():
    for reg in hd1910.REGISTERS:
        if reg.scale is None:
            continue
        low, high = reg.count_range
        for count in {low, (low + high) // 2, high, 0 if low <= 0 <= high else low}:
            assert hd1910.from_si(reg, hd1910.to_si(reg, count)) == count, reg.name
            assert hd1910.decode(reg, hd1910.encode(reg, count)) == count, reg.name


def test_sign_and_magnitude_as_feetech_encodes_it():
    position = hd1910.register("present_position")
    load = hd1910.register("present_load")
    assert hd1910.decode(position, bytes.fromhex("18 05")) == 1304  # protocol page, example 2
    assert hd1910.decode(position, bytes.fromhex("C8 80")) == -200  # BIT15 set, magnitude 200
    assert hd1910.encode(position, -200) == bytes.fromhex("C8 80")
    assert hd1910.decode(load, bytes.fromhex("F4 05")) == -500  # BIT10 set, magnitude 500
    assert hd1910.encode(load, -500) == bytes.fromhex("F4 05")


def test_a_block_read_is_split_into_registers():
    packet, start, length = hd1910.read(1, "present_position", "present_temperature")
    assert packet == bytes.fromhex("FF FF 01 04 02 38 08 B8")
    assert (start, length) == (0x38, 8)
    # ID 2's reply in the protocol page's sync read example.
    reply = feetech.decode_reply(bytes.fromhex("FF FF 02 0A 00 FF 07 00 00 00 00 77 23 53"))
    counts = hd1910.decode_block(start, reply.parameters)
    assert counts == {
        "present_position": 2047,
        "present_speed": 0,
        "present_load": 0,
        "present_voltage": 0x77,
        "present_temperature": 0x23,
    }
    assert hd1910.to_si(hd1910.register("present_voltage"), counts["present_voltage"]) == (
        pytest.approx(11.9)
    )


@pytest.mark.parametrize(
    ("name", "value", "message"),
    [
        ("present_voltage", 25.5 + 1, "outside 0 to 25.5 V"),
        ("torque_limit", 1.5, "outside 0 to 1 1"),
        ("goal_position", math.nan, "finite number"),
        ("operating_mode", 0.0, "a code, flag or gain"),
    ],
)
def test_values_outside_a_register_are_refused(name, value, message):
    with pytest.raises(ContractError, match=message):
        hd1910.from_si(hd1910.register(name), value)


def test_a_count_outside_a_register_is_refused():
    with pytest.raises(ContractError, match="outside 0 to 2"):
        hd1910.encode(hd1910.register("torque_switch"), 3)
    with pytest.raises(ContractError, match="not a whole number"):
        hd1910.encode(hd1910.register("torque_switch"), True)


EEPROM = [reg.name for reg in hd1910.REGISTERS if reg.area is Area.EEPROM]


@pytest.mark.parametrize("name", EEPROM)
def test_a_persistent_write_is_refused_by_default(name):
    reg = hd1910.register(name)
    count = reg.count_range[0]
    with pytest.raises(PersistentWriteRefused, match="EEPROM"):
        hd1910.write(1, name, count)


def test_opening_the_lock_is_a_persistent_write():
    with pytest.raises(PersistentWriteRefused, match="opens the lock"):
        hd1910.write(1, "lock_flag", 0)
    # Closing it is not persistent, but no register is confirmed on the HD1910 yet.
    with pytest.raises(RegisterNotConfirmed, match="plan rule 8"):
        hd1910.write(1, "lock_flag", 1)


def test_a_confirmation_must_match_the_register_and_value():
    wrong = PersistentWriteConfirmation(parameter="id", value=3, confirmed_by="test")
    with pytest.raises(PersistentWriteRefused):
        hd1910.write(1, "id", 2, confirmation=wrong)
    right = PersistentWriteConfirmation(parameter="id", value=2, confirmed_by="test")
    # Past the persistent guard, the provisional source still stops it (plan rule 8).
    with pytest.raises(RegisterNotConfirmed):
        hd1910.write(1, "id", 2, confirmation=right)


@pytest.mark.parametrize("name", [r.name for r in hd1910.REGISTERS if r.area is Area.SRAM])
def test_no_register_can_be_written_before_it_is_confirmed(name):
    reg = hd1910.register(name)
    count = 1 if reg.name == "lock_flag" else reg.count_range[0]
    with pytest.raises(RegisterNotConfirmed, match="HLS table, not confirmed on HD1910"):
        hd1910.write(1, name, count)


def test_a_confirmed_sram_register_is_written(monkeypatch):
    import dataclasses

    confirmed = dataclasses.replace(hd1910.register("torque_limit"), confirmed=True)
    monkeypatch.setitem(hd1910.BY_NAME, "torque_limit", confirmed)
    packet = hd1910.write(1, "torque_limit", 300)  # the wiki's "降到 30%"
    assert packet == feetech.write(1, 48, bytes.fromhex("2C 01"))


def test_a_read_only_register_cannot_be_written():
    with pytest.raises(ContractError, match="read-only"):
        hd1910.write(1, "present_position", 0)


def test_every_status_bit_becomes_a_fault():
    faults = hd1910.status_faults(0b0011_0101)
    assert [f.code for f in faults] == ["hd1910:voltage", "overheat", "hd1910:bit4", "hd1910:bit5"]
    assert hd1910.status_faults(0) == ()
    assert [f.code for f in hd1910.status_faults(0b1010)] == ["sensor", "overload"]
