"""The FT-SCS packets against the worked examples in Feetech's protocol page (plan step 9).

Source: "FT-SCS 自定义协议" in Feetech's wiki (docs/targets.md section 1.1),
github.com/ftservo/ftservo-wiki at commit 5637b79,
docs/reference/protocol/ft-scs.md. Each frame below is copied from it, byte for byte.
"""

from __future__ import annotations

import pytest

from servobench.adapters import feetech
from servobench.adapters.feetech import BadReply, decode_reply, split_frames


def b(text: str) -> bytes:
    return bytes.fromhex(text)


# Every frame in the page, instruction and reply, by its example number.
EXAMPLE_FRAMES = [
    "FF FF 01 02 01 FB",  # 1 PING ID 1
    "FF FF 01 02 00 FC",  # 1 its reply
    "FF FF 01 04 02 38 02 BE",  # 2 READ position of ID 1
    "FF FF 01 04 00 18 05 DD",  # 2 its reply: 1304
    "FF FF FE 04 03 05 01 F4",  # 3 WRITE ID 1 by broadcast
    "FF FF 01 09 03 2A 00 08 00 00 E8 03 D5",  # 4 WRITE position, time, speed
    *(  # 5 REG WRITE to IDs 1 to 10, and their replies
        f"FF FF {i:02X} 09 04 2A 00 08 00 00 E8 03 {0xD5 - i:02X}" for i in range(1, 11)
    ),
    *(f"FF FF {i:02X} 02 00 {0xFD - i:02X}" for i in range(1, 11)),
    "FF FF FE 02 05 FA",  # 6 ACTION
    "FF FF FE 20 83 2A 06 01 00 08 00 00 E8 03 02 00 08 00 00 E8 03 03 00 08 00 00 E8 03"
    " 04 00 08 00 00 E8 03 58",  # 7 SYNC WRITE
    "FF FF FE 06 82 38 08 01 02 36",  # 8 SYNC READ
    "FF FF 01 0A 00 00 08 00 00 00 00 79 1E 55",  # 8 reply of ID 1
    "FF FF 02 0A 00 FF 07 00 00 00 00 77 23 53",  # 8 reply of ID 2
    "FF FF 01 02 0A F2",  # 9 RESET (never sent by servobench)
    "FF FF 01 02 0B F1",  # 10 calibrate to neutral (never sent)
    "FF FF 01 04 0B 00 04 EB",  # 11 calibrate to 1024 (never sent)
    "FF FF 01 02 06 F6",  # restore (never sent)
    "FF FF 01 02 09 F3",  # backup (never sent)
    "FF FF 01 02 08 F4",  # restart (never sent)
]


@pytest.mark.parametrize("text", EXAMPLE_FRAMES)
def test_the_checksum_matches_every_example_in_the_page(text):
    data = b(text)
    assert feetech.checksum(data[2:-1]) == data[-1]


def test_the_page_lists_these_frames_in_full():
    # The REG WRITE checksums above are generated; spot-check two against the page.
    assert "FF FF 01 09 04 2A 00 08 00 00 E8 03 D4" in EXAMPLE_FRAMES
    assert "FF FF 0A 09 04 2A 00 08 00 00 E8 03 CB" in EXAMPLE_FRAMES
    assert "FF FF 0A 02 00 F3" in EXAMPLE_FRAMES


def test_instruction_frames_are_encoded_as_in_the_page():
    position_time_speed = b("00 08 00 00 E8 03")
    assert feetech.ping(1) == b("FF FF 01 02 01 FB")
    assert feetech.read(1, 0x38, 2) == b("FF FF 01 04 02 38 02 BE")
    assert feetech.write(feetech.BROADCAST_ID, 0x05, b("01")) == b("FF FF FE 04 03 05 01 F4")
    assert feetech.write(1, 0x2A, position_time_speed) == b(
        "FF FF 01 09 03 2A 00 08 00 00 E8 03 D5"
    )
    for servo_id in range(1, 11):
        assert feetech.reg_write(servo_id, 0x2A, position_time_speed) == b(
            f"FF FF {servo_id:02X} 09 04 2A 00 08 00 00 E8 03 {0xD5 - servo_id:02X}"
        )
    assert feetech.action() == b("FF FF FE 02 05 FA")
    assert feetech.sync_write(0x2A, {i: position_time_speed for i in (1, 2, 3, 4)}) == b(
        "FF FF FE 20 83 2A 06 01 00 08 00 00 E8 03 02 00 08 00 00 E8 03 03 00 08 00 00 E8 03"
        " 04 00 08 00 00 E8 03 58"
    )
    assert feetech.sync_read(0x38, 8, [1, 2]) == b("FF FF FE 06 82 38 08 01 02 36")


def test_replies_are_decoded_as_in_the_page():
    assert decode_reply(b("FF FF 01 02 00 FC"), expected_id=1, expected_parameters=0) == (
        feetech.Reply(servo_id=1, status=0, parameters=b"")
    )
    reply = decode_reply(b("FF FF 01 04 00 18 05 DD"), expected_id=1, expected_parameters=2)
    assert int.from_bytes(reply.parameters, "little") == 1304  # "当前的位置为1304"
    first = decode_reply(b("FF FF 01 0A 00 00 08 00 00 00 00 79 1E 55"), expected_id=1)
    second = decode_reply(b("FF FF 02 0A 00 FF 07 00 00 00 00 77 23 53"), expected_id=2)
    assert int.from_bytes(first.parameters[:2], "little") == 2048
    assert int.from_bytes(second.parameters[:2], "little") == 2047
    assert (first.parameters[6], first.parameters[7]) == (0x79, 0x1E)


def test_a_bad_checksum_is_refused():
    with pytest.raises(BadReply, match="bad checksum: the reply says 0xdc"):
        decode_reply(b("FF FF 01 04 00 18 05 DC"))


@pytest.mark.parametrize(
    "text",
    [
        "",
        "FF",
        "FF FF 01",
        "FF FF 01 04 00",
        "FF FF 01 04 00 18 05",  # one byte short: the checksum never came
    ],
)
def test_a_truncated_reply_is_refused(text):
    with pytest.raises(BadReply, match="truncated reply"):
        decode_reply(b(text))


@pytest.mark.parametrize(
    ("text", "kwargs", "message"),
    [
        ("FE FF 01 02 00 FC", {}, "does not start with FF FF"),
        ("FF FF 01 02 00 FC 00", {}, "1 bytes after the end"),
        ("FF FF 01 01 00 FD", {}, "length byte is 1"),
        ("FF FF 02 02 00 FB", {"expected_id": 1}, "reply from ID 2, expected ID 1"),
        ("FF FF 01 02 00 FC", {"expected_parameters": 2}, "0 parameter bytes, expected 2"),
    ],
)
def test_a_malformed_or_unexpected_reply_is_refused(text, kwargs, message):
    with pytest.raises(BadReply, match=message):
        decode_reply(b(text), **kwargs)


def test_every_status_bit_is_kept():
    body = bytes((1, 2, 0b1010_0101))
    reply = decode_reply(feetech.HEADER + body + bytes((feetech.checksum(body),)))
    assert reply.status == 0xA5
    assert reply.status_bits == (0, 2, 5, 7)


def test_a_bad_reply_is_a_communication_error():
    from servobench.contract import CommunicationError

    assert issubclass(BadReply, CommunicationError)


def test_a_stream_is_cut_into_frames():
    stream = b("00 13 FF FF 01 02 00 FC FF FF FF 01 04 00 18 05 DD FF FF 01 04")
    frames, rest, skipped = split_frames(stream)
    assert frames == [b("FF FF 01 02 00 FC"), b("FF FF 01 04 00 18 05 DD")]
    assert rest == b("FF FF 01 04")  # still arriving
    assert skipped == b("00 13 FF")
    frames, rest, skipped = split_frames(rest + b("00 18 05 DD 42 FF"))
    assert frames == [b("FF FF 01 04 00 18 05 DD")]
    assert (rest, skipped) == (b("FF"), b("42"))


@pytest.mark.parametrize(
    ("call", "message"),
    [
        (lambda: feetech.ping(254 + 1), "outside 0 to 253"),
        (lambda: feetech.read(feetech.BROADCAST_ID, 0x38, 2), "outside 0 to 253"),
        (lambda: feetech.read(1, 0x38, 0), "not 1 to 255"),
        (lambda: feetech.read(1, 256, 1), "not one byte"),
        (lambda: feetech.write(1, 0x28, b""), "at least one data byte"),
        (lambda: feetech.sync_write(0x2A, {1: b"\x00", 2: b"\x00\x00"}), "same number of bytes"),
        (lambda: feetech.sync_read(0x38, 2, []), "at least one servo ID"),
        (lambda: feetech.ping(True), "not a whole number"),
    ],
)
def test_bad_requests_are_refused_before_encoding(call, message):
    with pytest.raises(ValueError, match=message):
        call()


def test_only_the_needed_instructions_exist():
    assert {i.name for i in feetech.Instruction} == {
        "PING",
        "READ",
        "WRITE",
        "REG_WRITE",
        "ACTION",
        "SYNC_READ",
        "SYNC_WRITE",
    }
