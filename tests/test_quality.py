"""Whether the file is worth drawing a conclusion from at all."""

from __future__ import annotations

from decimal import Decimal

import pytest

from paritycheck.checks.quality import (
    CHECK_CLIFF,
    CHECK_DUPLICATE,
    CHECK_FRESHNESS_UNKNOWN,
    CHECK_IMPLAUSIBLE,
    CHECK_MIXED_CURRENCY,
    CHECK_MIXED_TAX,
    CHECK_STALE,
    check_cliffs,
    check_consistency,
    check_duplicates,
    check_freshness,
    check_prices,
)
from paritycheck.findings import Severity
from tests.helpers import checks, obs


class TestFreshness:
    def test_captures_hours_apart_are_flagged(self):
        found = check_freshness(
            [
                obs("direct", "320.00", captured_at="2027-06-01 09:00"),
                obs("expedia", "320.00", captured_at="2027-05-28 11:00"),
            ],
            max_age_hours=24,
        )
        assert checks(found) == [CHECK_STALE]
        assert found[0].channel == "expedia"

    def test_captures_close_together_are_fine(self):
        found = check_freshness(
            [
                obs("direct", "320.00", captured_at="2027-06-01 09:00"),
                obs("expedia", "320.00", captured_at="2027-06-01 09:30"),
            ]
        )
        assert found == []

    def test_age_is_measured_against_the_file_not_the_clock(self):
        # A file is a snapshot of a moment. It should check the same way next
        # April as it did the morning it was pulled.
        found = check_freshness(
            [
                obs("direct", "320.00", captured_at="2020-01-01 09:00"),
                obs("expedia", "320.00", captured_at="2020-01-01 09:30"),
            ]
        )
        assert found == []

    def test_no_timestamps_at_all_is_a_note(self):
        found = check_freshness([obs("direct", "320.00"), obs("expedia", "320.00")])
        assert checks(found) == [CHECK_FRESHNESS_UNKNOWN]
        assert found[0].severity is Severity.INFO

    def test_a_channel_is_named_once_however_many_rows_are_stale(self):
        found = check_freshness(
            [
                obs("direct", "320.00", captured_at="2027-06-01 09:00"),
                obs("expedia", "320.00", captured_at="2027-05-28 11:00"),
                obs("expedia", "340.00", stay_date="2027-07-15", captured_at="2027-05-28 11:00"),
            ]
        )
        assert len(found) == 1

    def test_the_threshold_can_be_widened(self):
        pair = [
            obs("direct", "320.00", captured_at="2027-06-01 09:00"),
            obs("expedia", "320.00", captured_at="2027-05-31 09:00"),
        ]
        assert check_freshness(pair, max_age_hours=12) != []
        assert check_freshness(pair, max_age_hours=48) == []


class TestConsistency:
    def test_tax_and_no_tax_on_the_same_night(self):
        found = check_consistency(
            [obs("direct", "320.00", tax_basis="gross"), obs("expedia", "280.00", tax_basis="net")]
        )
        assert CHECK_MIXED_TAX in checks(found)

    def test_the_same_tax_basis_is_fine(self):
        found = check_consistency(
            [obs("direct", "320.00", tax_basis="net"), obs("expedia", "280.00", tax_basis="net")]
        )
        assert found == []

    def test_an_unstated_basis_is_not_a_conflict(self):
        found = check_consistency(
            [obs("direct", "320.00", tax_basis="gross"), obs("expedia", "280.00", tax_basis="(unstated)")]
        )
        assert CHECK_MIXED_TAX not in checks(found)

    def test_two_currencies_on_the_same_night(self):
        found = check_consistency(
            [obs("direct", "320.00", currency="EUR"), obs("expedia", "280.00", currency="GBP")]
        )
        assert CHECK_MIXED_CURRENCY in checks(found)

    def test_the_tool_says_it_will_not_convert(self):
        found = check_consistency(
            [obs("direct", "320.00", currency="EUR"), obs("expedia", "280.00", currency="GBP")]
        )
        assert "does not convert" in found[0].message

    def test_different_nights_do_not_clash(self):
        found = check_consistency(
            [
                obs("direct", "320.00", currency="EUR"),
                obs("expedia", "280.00", stay_date="2027-07-15", currency="GBP"),
            ]
        )
        assert found == []


class TestPrices:
    @pytest.mark.parametrize("price", ["0.00", "-1.00", "-320.00"])
    def test_nothing_at_or_below_zero_is_a_rate(self, price):
        found = check_prices([obs("direct", price)])
        assert checks(found) == [CHECK_IMPLAUSIBLE]

    def test_an_absurdly_large_price(self):
        found = check_prices([obs("direct", "320000.00")])
        assert checks(found) == [CHECK_IMPLAUSIBLE]
        assert "in cents" in found[0].message

    def test_the_ceiling_can_be_moved(self):
        assert check_prices([obs("direct", "5000.00")], max_price=Decimal("1000")) != []
        assert check_prices([obs("direct", "5000.00")], max_price=Decimal("10000")) == []

    def test_an_ordinary_price_says_nothing(self):
        assert check_prices([obs("direct", "320.00")]) == []

    def test_a_closed_row_has_no_price_to_judge(self):
        assert check_prices([obs("direct", None, available=False)]) == []


class TestCliffs:
    def test_a_rate_that_trebles_overnight(self):
        found = check_cliffs(
            [
                obs("booking.com", "610.00", stay_date="2027-07-15"),
                obs("booking.com", "1610.00", stay_date="2027-07-16"),
            ]
        )
        assert checks(found) == [CHECK_CLIFF]

    def test_a_rate_that_collapses_overnight(self):
        found = check_cliffs(
            [
                obs("booking.com", "600.00", stay_date="2027-07-15"),
                obs("booking.com", "100.00", stay_date="2027-07-16"),
            ]
        )
        assert checks(found) == [CHECK_CLIFF]

    def test_an_ordinary_move_is_left_alone(self):
        found = check_cliffs(
            [
                obs("booking.com", "320.00", stay_date="2027-07-15"),
                obs("booking.com", "360.00", stay_date="2027-07-16"),
            ]
        )
        assert found == []

    def test_only_consecutive_nights_are_compared(self):
        found = check_cliffs(
            [
                obs("booking.com", "320.00", stay_date="2027-07-15"),
                obs("booking.com", "1320.00", stay_date="2027-07-30"),
            ]
        )
        assert found == []

    def test_channels_are_not_compared_against_each_other(self):
        found = check_cliffs(
            [
                obs("direct", "320.00", stay_date="2027-07-15"),
                obs("booking.com", "1320.00", stay_date="2027-07-16"),
            ]
        )
        assert found == []

    def test_the_threshold_can_be_moved(self):
        pair = [
            obs("booking.com", "100.00", stay_date="2027-07-15"),
            obs("booking.com", "150.00", stay_date="2027-07-16"),
        ]
        assert check_cliffs(pair, threshold_pct=Decimal("20")) != []
        assert check_cliffs(pair, threshold_pct=Decimal("80")) == []

    def test_a_zero_price_is_not_a_baseline_to_divide_by(self):
        found = check_cliffs(
            [
                obs("booking.com", "0.00", stay_date="2027-07-15"),
                obs("booking.com", "320.00", stay_date="2027-07-16"),
            ]
        )
        assert found == []


class TestDuplicates:
    def test_the_same_offer_at_two_prices(self):
        found = check_duplicates([obs("booking.com", "355.00"), obs("booking.com", "360.00")])
        assert checks(found) == [CHECK_DUPLICATE]

    def test_the_cheaper_one_is_named_as_the_one_that_counts(self):
        found = check_duplicates([obs("booking.com", "355.00"), obs("booking.com", "360.00")])
        assert "355.00" in found[0].message

    def test_the_same_offer_at_the_same_price_is_not_worth_saying(self):
        found = check_duplicates([obs("booking.com", "360.00"), obs("booking.com", "360.00")])
        assert found == []

    def test_two_channels_are_not_a_duplicate(self):
        found = check_duplicates([obs("direct", "355.00"), obs("booking.com", "360.00")])
        assert found == []

    def test_two_board_bases_are_not_a_duplicate(self):
        found = check_duplicates(
            [obs("booking.com", "355.00", meal_plan="RO"), obs("booking.com", "360.00")]
        )
        assert found == []
