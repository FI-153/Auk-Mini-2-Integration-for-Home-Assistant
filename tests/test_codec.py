"""Codec tests — the timestamp encoding is the highest-risk logic in the repo."""

from datetime import datetime

import pytest

from custom_components.auk_mini2.auk_ble import (
    decode_wallclock,
    encode_wallclock,
    parse_line,
)


def test_encode_known_vector():
    # epoch 1_000_000_000 == 2001-09-09T01:46:40Z == 0x3B9ACA00
    assert encode_wallclock(datetime(2001, 9, 9, 1, 46, 40)) == "3B 9A CA 00"


def test_decode_known_vector():
    assert decode_wallclock("3B 9A CA 00") == datetime(2001, 9, 9, 1, 46, 40)


def test_roundtrip():
    value = datetime(2026, 7, 29, 16, 30, 5)
    assert decode_wallclock(encode_wallclock(value)) == value


def test_encode_rejects_aware_datetime():
    from datetime import timezone

    with pytest.raises(ValueError):
        encode_wallclock(datetime(2026, 1, 1, tzinfo=timezone.utc))


def test_decode_rejects_wrong_length():
    with pytest.raises(ValueError):
        decode_wallclock("3B 9A CA")


def test_dst_is_a_non_issue_for_wallclock_encoding():
    """The device stores naive wall-clock; encoding never consults a timezone.

    Winter and summer datetimes with the same wall-clock digits must encode
    to values exactly 181 days apart — no DST offset can leak in, because
    the codec relabels naive local time as UTC.
    """
    winter = datetime(2026, 1, 10, 6, 0)
    summer = datetime(2026, 7, 10, 6, 0)
    delta = decode_wallclock(encode_wallclock(summer)) - decode_wallclock(
        encode_wallclock(winter)
    )
    assert delta.days == 181
    assert delta.seconds == 0


def test_parse_line():
    assert parse_line("LC_STATE 01") == ("LC_STATE", "01")
    assert parse_line("LIGHT_CYCLE_ON_TIME 3B 9A CA 00") == (
        "LIGHT_CYCLE_ON_TIME",
        "3B 9A CA 00",
    )
    assert parse_line("  ") is None
