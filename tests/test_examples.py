"""The committed examples, which the README describes.

If any of these stop being true, the README is lying about what the tool
does, so the build should break.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from paritycheck import check_file
from paritycheck.findings import Severity

EXAMPLES = Path(__file__).parent.parent / "examples"


@pytest.fixture(scope="module")
def clean():
    return check_file(EXAMPLES / "rates_clean.csv")


@pytest.fixture(scope="module")
def messy():
    return check_file(
        EXAMPLES / "rates_messy.csv", mapping=EXAMPLES / "room_mapping.csv"
    )


class TestCleanExample:
    def test_it_passes(self, clean):
        assert clean.findings == []

    def test_every_channel_price_was_compared(self, clean):
        assert clean.comparisons_made == 12
        assert clean.comparisons_skipped == 0

    def test_the_channels_are_found(self, clean):
        assert clean.channels == ["booking.com", "direct", "expedia"]


class TestMessyExample:
    def test_it_fails(self, messy):
        assert messy.errors > 0

    @pytest.mark.parametrize(
        "check",
        [
            "undercut-by-channel",
            "direct-closed-channel-open",
            "mixed-tax-basis",
            "duplicate-observation",
            "implausible-price",
            "price-cliff",
            "stale-snapshot",
            "unmapped-room",
            "net-inversion",
            "no-direct-rate",
            "not-comparable",
        ],
    )
    def test_each_problem_is_found(self, messy, check):
        assert check in messy.by_check()

    def test_the_real_breach_is_found(self, messy):
        breaches = messy.by_check()["undercut-by-channel"]
        assert any("299.00" in f.message for f in breaches)

    def test_the_lookalike_breach_is_not_called_one(self, messy):
        # Expedia also shows 299.00 against the hotel's 320.00, but it is
        # room-only against bed and breakfast. That is the whole point of
        # this tool, so it gets a test of its own.
        breaches = messy.by_check()["undercut-by-channel"]
        assert not any(f.channel == "expedia" for f in breaches)

    def test_the_lookalike_is_explained_instead(self, messy):
        excuses = messy.by_check()["not-comparable"]
        assert any(
            f.channel == "expedia" and "board basis" in f.message for f in excuses
        )

    def test_every_not_comparable_finding_gives_a_reason(self, messy):
        # An empty reason reads as a bug, because it is one.
        for finding in messy.by_check()["not-comparable"]:
            assert "not the same offer" in finding.message
            tail = finding.message.split("own rate:")[1]
            assert tail.strip() not in {".", ". Not judged."}

    def test_a_zero_own_price_does_not_become_everyone_s_benchmark(self, messy):
        # The suite is exported at 0.00 direct on the 16th. If that counted
        # as a price, every channel would look dearer than the hotel.
        above = messy.by_check().get("above-direct", [])
        assert not any(f.stay_date == "2027-07-16" and f.room_code == "SUIT" for f in above)

    def test_the_total_gap_is_reported(self, messy):
        amounts = [f.amount for f in messy.by_check()["undercut-by-channel"]]
        assert amounts == ["21.00", "5.00"]

    def test_the_mapping_matched_the_channel_room_names(self, messy):
        # Booking calls it "Double Room with Sea View" and the hotel calls it
        # DBLSV. Without the mapping there would be no breach to find.
        assert any(
            f.room_code == "DBLSV" for f in messy.by_check()["undercut-by-channel"]
        )


class TestWithoutTheMapping:
    def test_unmapped_names_hide_the_breach(self):
        # Worth proving rather than asserting in prose: a parity report
        # without a room mapping mostly reports nothing, and nothing looks
        # like good news.
        report = check_file(EXAMPLES / "rates_messy.csv")
        assert "undercut-by-channel" not in report.by_check()

    def test_and_says_why_it_found_nothing(self):
        report = check_file(EXAMPLES / "rates_messy.csv")
        assert report.comparisons_made == 0
        assert report.comparisons_skipped == 13
