"""The comparison, and above all what it refuses to compare."""

from __future__ import annotations

from decimal import Decimal

import pytest

from paritycheck.checks.parity import (
    CHECK_ABOVE,
    CHECK_NO_DIRECT,
    CHECK_NOT_COMPARABLE,
    CHECK_UNDERCUT,
    check_parity,
)
from paritycheck.findings import Severity
from tests.helpers import checks, obs


def run(observations, direct="direct", tolerance="1.00"):
    return check_parity(observations, direct, Decimal(tolerance))


class TestBreaches:
    def test_a_channel_under_direct_is_an_error(self):
        result = run([obs("direct", "320.00"), obs("booking.com", "299.00")])
        assert checks(result.findings) == [CHECK_UNDERCUT]
        assert result.findings[0].severity is Severity.ERROR

    def test_the_gap_is_reported_as_an_amount(self):
        result = run([obs("direct", "320.00"), obs("booking.com", "299.00")])
        assert result.findings[0].amount == "21.00"

    def test_the_message_names_both_prices(self):
        message = run([obs("direct", "320.00"), obs("booking.com", "299.00")]).findings[0].message
        assert "299.00" in message and "320.00" in message

    def test_matching_prices_say_nothing(self):
        assert run([obs("direct", "320.00"), obs("booking.com", "320.00")]).findings == []

    def test_a_channel_above_direct_is_only_a_note(self):
        result = run([obs("direct", "320.00"), obs("booking.com", "340.00")])
        assert checks(result.findings) == [CHECK_ABOVE]
        assert result.findings[0].severity is Severity.INFO

    @pytest.mark.parametrize("price", ["319.50", "319.01", "320.00", "320.99"])
    def test_inside_the_tolerance_nothing_is_said(self, price):
        assert run([obs("direct", "320.00"), obs("booking.com", price)]).findings == []

    def test_the_tolerance_can_be_widened(self):
        pair = [obs("direct", "320.00"), obs("booking.com", "315.00")]
        assert run(pair).findings != []
        assert run(pair, tolerance="10.00").findings == []

    def test_every_channel_is_judged_separately(self):
        result = run(
            [obs("direct", "320.00"), obs("booking.com", "299.00"), obs("expedia", "280.00")]
        )
        assert checks(result.findings) == [CHECK_UNDERCUT, CHECK_UNDERCUT]

    def test_the_total_gap_adds_up(self):
        result = run(
            [obs("direct", "320.00"), obs("booking.com", "299.00"), obs("expedia", "300.00")]
        )
        assert result.lost_per_night == Decimal("41.00")


class TestWhatIsRefused:
    @pytest.mark.parametrize(
        "field,value",
        [
            ("meal_plan", "RO"),
            ("cancellation", "non_refundable"),
            ("occupancy", 1),
            ("min_nights", 3),
            ("tax_basis", "net"),
            ("currency", "GBP"),
        ],
    )
    def test_a_cheaper_but_different_offer_is_not_a_breach(self, field, value):
        # This is the whole thesis. A prepaid room-only rate undercutting a
        # flexible half-board rate is not a breach; it is a different thing
        # costing a different amount, and calling it a breach is how these
        # reports stop being read.
        result = run([obs("direct", "320.00"), obs("booking.com", "299.00", **{field: value})])
        assert checks(result.findings) == [CHECK_NOT_COMPARABLE]
        assert result.compared == 0
        assert result.skipped == 1

    def test_the_reason_is_named(self):
        result = run([obs("direct", "320.00"), obs("booking.com", "299.00", meal_plan="RO")])
        assert "board basis" in result.findings[0].message

    def test_more_than_one_reason_is_named(self):
        result = run(
            [obs("direct", "320.00"), obs("booking.com", "299.00", meal_plan="RO", occupancy=1)]
        )
        message = result.findings[0].message
        assert "board basis" in message and "occupancy" in message

    def test_the_nearest_own_rate_is_the_one_explained(self):
        # With two own rates for the night, the comparison that failed by the
        # least is the one worth telling somebody about.
        result = run(
            [
                obs("direct", "320.00", meal_plan="RO", occupancy=1, cancellation="non_refundable"),
                obs("direct", "340.00", meal_plan="HB"),
                obs("booking.com", "299.00"),
            ]
        )
        assert len(result.findings[0].message.split(";")) == 1

    def test_a_not_comparable_offer_never_counts_as_a_breach(self):
        result = run([obs("direct", "320.00"), obs("booking.com", "1.00", meal_plan="RO")])
        assert CHECK_UNDERCUT not in checks(result.findings)


class TestMissingSides:
    def test_a_night_you_do_not_sell_at_all(self):
        result = run([obs("direct", "320.00"), obs("booking.com", "299.00", stay_date="2027-08-01")])
        assert CHECK_NO_DIRECT in checks(result.findings)

    def test_no_direct_channel_at_all_is_an_error_about_the_run(self):
        result = run([obs("booking.com", "299.00")])
        assert result.findings[0].severity is Severity.ERROR
        assert "--direct-channel" in result.findings[0].message

    def test_the_direct_channel_name_is_matched_loosely(self):
        result = check_parity(
            [obs("Direct ", "320.00"), obs("booking.com", "299.00")],
            "direct",
            Decimal("1.00"),
        )
        assert checks(result.findings) == [CHECK_UNDERCUT]

    def test_a_different_direct_channel_name(self):
        result = check_parity(
            [obs("hotel website", "320.00"), obs("booking.com", "299.00")],
            "hotel website",
            Decimal("1.00"),
        )
        assert checks(result.findings) == [CHECK_UNDERCUT]

    def test_your_own_closed_night_is_not_a_parity_verdict(self):
        # It is an availability problem, and the availability check reports
        # it. Saying it twice in two vocabularies helps nobody.
        result = run([obs("direct", None, available=False), obs("booking.com", "299.00")])
        assert result.findings == []

    def test_a_closed_channel_row_is_not_judged(self):
        result = run([obs("direct", "320.00"), obs("booking.com", None, available=False)])
        assert result.findings == []


class TestPricesThatAreNotPrices:
    def test_your_own_zero_does_not_make_everyone_a_breach(self):
        result = run([obs("direct", "0.00"), obs("booking.com", "299.00")])
        assert result.findings == []

    def test_a_channel_zero_is_not_read_as_the_cheapest_room(self):
        result = run([obs("direct", "320.00"), obs("booking.com", "0.00")])
        assert result.findings == []

    def test_a_negative_price_is_ignored_too(self):
        result = run([obs("direct", "320.00"), obs("booking.com", "-50.00")])
        assert result.findings == []


class TestDuplicates:
    def test_the_cheapest_own_rate_is_the_one_defended(self):
        # A guest is shown the lower of two identical offers, so that is the
        # price parity has to hold against.
        result = run(
            [obs("direct", "320.00"), obs("direct", "290.00"), obs("booking.com", "299.00")]
        )
        assert checks(result.findings) == [CHECK_ABOVE]

    def test_a_duplicated_channel_price_is_judged_on_both(self):
        result = run(
            [obs("direct", "320.00"), obs("booking.com", "299.00"), obs("booking.com", "310.00")]
        )
        assert checks(result.findings) == [CHECK_UNDERCUT, CHECK_UNDERCUT]


class TestCounters:
    def test_comparisons_are_counted(self):
        result = run(
            [
                obs("direct", "320.00"),
                obs("booking.com", "320.00"),
                obs("expedia", "320.00"),
            ]
        )
        assert result.compared == 2
        assert result.skipped == 0

    def test_skipped_offers_are_counted(self):
        result = run(
            [obs("direct", "320.00"), obs("booking.com", "299.00", meal_plan="RO")]
        )
        assert result.compared == 0
        assert result.skipped == 1
