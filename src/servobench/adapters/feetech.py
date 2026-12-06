"""Feetech's FT-SCS serial protocol: packets to send, and replies checked byte by byte.

The facts are in ``docs/targets.md`` section 1.1, from Feetech's protocol page
("FT-SCS 自定义协议", which transcribes Feetech's official "舵机SCS通信协议").
This module knows packets only; what the bytes inside them mean is the memory
table's business (``servobench.adapters.hd1910``). It does no I/O.

An instruction frame is ``FF FF``, ID, length, instruction, parameters,
checksum; a reply frame has the servo's status byte where the instruction was.
The length counts the parameters plus 2. The checksum is the bitwise NOT of
the low byte of the sum of every byte after ``FF FF`` before the checksum.

Only the instructions servobench needs are encoded: PING, READ, WRITE,
REG WRITE, ACTION, SYNC READ and SYNC WRITE. The protocol also has RESET,
position calibration, parameter restore and backup, and restart; none of them
is encoded, on purpose. RESET may clear a device state, which only a human
does (plan rule 4); calibration, restore and backup change what the servo
keeps through a power cycle (plan rule 2).

A reply that cannot be trusted raises ``BadReply``, naming what was wrong: a
truncated frame, a wrong header, a length that disagrees with the bytes, a bad
checksum, a reply from another ID, or the wrong number of parameters. A good
reply keeps its status byte as it came; every set bit is listed in
``Reply.status_bits``, and none is dropped.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from enum import IntEnum

from servobench.contract import CommunicationError

HEADER = b"\xff\xff"
BROADCAST_ID = 0xFE
MAX_ID = 253
_OVERHEAD = 4  # FF FF, ID, length; the length byte counts the rest


class Instruction(IntEnum):
    PING = 0x01
    READ = 0x02
    WRITE = 0x03
    REG_WRITE = 0x04
    ACTION = 0x05
    SYNC_READ = 0x82
    SYNC_WRITE = 0x83


class BadReply(CommunicationError):
    """A reply frame that is truncated, malformed, corrupted or from the wrong servo."""


def checksum(body: bytes | Sequence[int]) -> int:
    """The FT-SCS checksum of ``body`` (ID, length, instruction or status, parameters)."""
    return ~sum(body) & 0xFF


def frame(servo_id: int, instruction: int, parameters: bytes = b"") -> bytes:
    """An instruction frame. ``servo_id`` is 0 to 253, or ``BROADCAST_ID``."""
    _check_id(servo_id, broadcast=True)
    if not 0 <= instruction <= 0xFF:
        raise ValueError(f"instruction {instruction!r} is not one byte")
    if len(parameters) > 0xFF - 2:
        raise ValueError(f"{len(parameters)} parameter bytes do not fit in one frame")
    body = bytes((servo_id, len(parameters) + 2, instruction)) + bytes(parameters)
    return HEADER + body + bytes((checksum(body),))


def ping(servo_id: int) -> bytes:
    return frame(servo_id, Instruction.PING)


def read(servo_id: int, address: int, length: int) -> bytes:
    """Read ``length`` bytes of the memory table from ``address``."""
    _check_id(servo_id, broadcast=False)
    _check_byte(address, "address")
    _check_count(length, "length")
    return frame(servo_id, Instruction.READ, bytes((address, length)))


def write(servo_id: int, address: int, data: bytes) -> bytes:
    """Write ``data`` into the memory table from ``address``.

    This is the bare packet: it knows nothing of what is stored there. Code that
    drives a servo writes through its memory table's guard
    (``servobench.adapters.hd1910.write``), which refuses persistent and
    unconfirmed registers.
    """
    _check_byte(address, "address")
    if not data:
        raise ValueError("a write needs at least one data byte")
    return frame(servo_id, Instruction.WRITE, bytes((address,)) + bytes(data))


def reg_write(servo_id: int, address: int, data: bytes) -> bytes:
    """Like ``write``, held by the servo until an ACTION arrives."""
    _check_byte(address, "address")
    if not data:
        raise ValueError("a write needs at least one data byte")
    return frame(servo_id, Instruction.REG_WRITE, bytes((address,)) + bytes(data))


def action(servo_id: int = BROADCAST_ID) -> bytes:
    """Carry out the REG WRITEs held by the servo (all servos, by default)."""
    return frame(servo_id, Instruction.ACTION)


def sync_read(address: int, length: int, servo_ids: Iterable[int]) -> bytes:
    """Read the same bytes from several servos; each replies with its own frame, in this order."""
    _check_byte(address, "address")
    _check_count(length, "length")
    ids = list(servo_ids)
    if not ids:
        raise ValueError("a sync read needs at least one servo ID")
    for servo_id in ids:
        _check_id(servo_id, broadcast=False)
    return frame(BROADCAST_ID, Instruction.SYNC_READ, bytes((address, length, *ids)))


def sync_write(address: int, data: Mapping[int, bytes]) -> bytes:
    """Write the same address, with the same number of bytes, on several servos at once."""
    _check_byte(address, "address")
    if not data:
        raise ValueError("a sync write needs at least one servo")
    lengths = {len(value) for value in data.values()}
    if len(lengths) != 1 or 0 in lengths:
        raise ValueError("a sync write writes the same number of bytes, at least one, to each")
    (length,) = lengths
    parameters = bytearray((address, length))
    for servo_id, value in data.items():
        _check_id(servo_id, broadcast=False)
        parameters += bytes((servo_id,)) + bytes(value)
    return frame(BROADCAST_ID, Instruction.SYNC_WRITE, bytes(parameters))


@dataclass(frozen=True)
class Reply:
    servo_id: int
    status: int  # the status byte as it came; 0 means no error
    parameters: bytes

    @property
    def status_bits(self) -> tuple[int, ...]:
        """The numbers of the status bits that are set, lowest first."""
        return tuple(bit for bit in range(8) if self.status >> bit & 1)


def decode_reply(
    data: bytes, *, expected_id: int | None = None, expected_parameters: int | None = None
) -> Reply:
    """One reply frame, exactly: every byte is checked, nothing is skipped or guessed.

    ``expected_id`` and ``expected_parameters`` (the number of parameter bytes)
    are checked when given: a READ of n bytes expects n, a PING or WRITE 0.
    """
    data = bytes(data)
    if len(data) < _OVERHEAD + 2:
        raise BadReply(
            f"truncated reply: {len(data)} bytes, a reply frame has at least {_OVERHEAD + 2}"
            f" ({data.hex(' ')})"
        )
    if data[:2] != HEADER:
        raise BadReply(f"reply does not start with FF FF ({data.hex(' ')})")
    servo_id, length = data[2], data[3]
    if length < 2:
        raise BadReply(f"reply length byte is {length}; it is at least 2 ({data.hex(' ')})")
    if len(data) < _OVERHEAD + length:
        raise BadReply(
            f"truncated reply: its length byte promises {_OVERHEAD + length} bytes, only"
            f" {len(data)} arrived ({data.hex(' ')})"
        )
    if len(data) > _OVERHEAD + length:
        raise BadReply(
            f"{len(data) - _OVERHEAD - length} bytes after the end of the reply frame"
            f" ({data.hex(' ')})"
        )
    body, received = data[2:-1], data[-1]
    if checksum(body) != received:
        raise BadReply(
            f"bad checksum: the reply says {received:#04x}, its bytes sum to"
            f" {checksum(body):#04x} ({data.hex(' ')})"
        )
    reply = Reply(servo_id=servo_id, status=data[4], parameters=data[5:-1])
    if expected_id is not None and servo_id != expected_id:
        raise BadReply(f"reply from ID {servo_id}, expected ID {expected_id} ({data.hex(' ')})")
    if expected_parameters is not None and len(reply.parameters) != expected_parameters:
        raise BadReply(
            f"reply has {len(reply.parameters)} parameter bytes, expected {expected_parameters}"
            f" ({data.hex(' ')})"
        )
    return reply


def split_frames(buffer: bytes) -> tuple[list[bytes], bytes, bytes]:
    """Cut a received byte stream into whole frames.

    Returns the whole frames found, in order; the bytes left over that may be
    the start of a frame still arriving; and the bytes skipped because they came
    before a ``FF FF`` header (noise, or the tail of a frame cut off). Frames
    are cut by their length byte only: ``decode_reply`` checks them. On a
    half-duplex bus the adapter may also hear its own request, which comes back
    as a frame like any other.
    """
    frames: list[bytes] = []
    skipped = bytearray()
    rest = bytes(buffer)
    while True:
        start = rest.find(HEADER)
        if start < 0:
            # A lone trailing FF may be the first byte of a header still arriving.
            keep = 1 if rest.endswith(b"\xff") else 0
            skipped += rest[: len(rest) - keep]
            return frames, rest[len(rest) - keep :], bytes(skipped)
        skipped += rest[:start]
        rest = rest[start:]
        # FF FF FF ...: the header is the last two FFs before the ID.
        while len(rest) > 2 and rest[2] == 0xFF:
            skipped += rest[:1]
            rest = rest[1:]
        if len(rest) < _OVERHEAD:
            return frames, rest, bytes(skipped)
        end = _OVERHEAD + rest[3]
        if len(rest) < end:
            return frames, rest, bytes(skipped)
        frames.append(rest[:end])
        rest = rest[end:]


def _check_id(servo_id: int, *, broadcast: bool) -> None:
    if isinstance(servo_id, bool) or not isinstance(servo_id, int):
        raise ValueError(f"servo ID {servo_id!r} is not a whole number")
    if broadcast and servo_id == BROADCAST_ID:
        return
    if not 0 <= servo_id <= MAX_ID:
        raise ValueError(f"servo ID {servo_id} is outside 0 to {MAX_ID}")


def _check_byte(value: int, what: str) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 0xFF:
        raise ValueError(f"{what} {value!r} is not one byte (0 to 255)")


def _check_count(value: int, what: str) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= 0xFF:
        raise ValueError(f"{what} {value!r} is not 1 to 255")
