"""What the hotel keeps, which is not what the shelf says."""

from __future__ import annotations

from decimal import Decimal

import pytest

from paritycheck.checks.value import (
    CHECK_NET_INVERSION,
    CHECK_NO_COMMISSION,
    check_value,
    net_value,
)
from tests.helpers import checks, obs


class TestNetValue:
    def test_commission_as_a_percentage(self):
        assert net_value(obs("booking.com", "200.00", commission_pct="15")) == Decimal("170.00")

    def test_commission_as_a_fraction(self):
        # Both 15 and 0.15 appear in these files. Nothing charges one per
        # cent, so anything at or below one is read as a fraction.
        assert net_value(obs("booking.com", "200.00", commission_pct="0.15")) == Decimal("170.00")

    def test_no_commission_means_no_net(self):
        assert net_value(obs("booking.com", "200.00")) is None

    def test_no_price_means_no_net(self):
        assert net_value(obs("booking.com", None, commission_pct="15")) is None

    def test_zero_commission_keeps_everything(self):
        assert net_value(obs("direct", "200.00", commission_pct="0")) == Decimal("200.00")

    def test_the_result_is_rounded_to_the_cent(self):
        assert net_value(obs("x", "199.99", commission_pct="17")) == Decimal("165.99")


class TestInversion:
    def test_a_dearer_shelf_that_pays_less(self):
        found = check_value(
            [
                obs("expedia", "650.00", commission_pct="25"),
                obs("booking.com", "610.00", commission_pct="15"),
            ],
            "direct",
        )
        assert CHECK_NET_INVERSION in checks(found)

    def test_the_shortfall_is_reported(self):
        found = check_value(
            [
                obs("expedia", "650.00", commission_pct="25"),
                obs("booking.com", "610.00", commission_pct="15"),
            ],
            "direct",
        )
        inversion = [f for f in found if f.check == CHECK_NET_INVERSION][0]
        assert inversion.amount == "31.00"

    def test_no_inversion_when_the_dearer_shelf_also_pays_more(self):
        found = check_value(
            [
                obs("expedia", "650.00", commission_pct="15"),
                obs("booking.com", "610.00", commission_pct="15"),
            ],
            "direct",
        )
        assert CHECK_NET_INVERSION not in checks(found)

    def test_channels_are_only_compared_on_the_same_offer(self):
        found = check_value(
            [
                obs("expedia", "650.00", commission_pct="25", meal_plan="HB"),
                obs("booking.com", "610.00", commission_pct="15", meal_plan="BB"),
            ],
            "direct",
        )
        assert CHECK_NET_INVERSION not in checks(found)

    def test_your_own_channel_is_left_out_of_it(self):
        found = check_value(
            [
                obs("direct", "650.00", commission_pct="0"),
                obs("booking.com", "610.00", commission_pct="15"),
            ],
            "direct",
        )
        assert CHECK_NET_INVERSION not in checks(found)


class TestMissingCommission:
    def test_a_channel_with_no_commission_is_named_once(self):
        found = check_value(
            [obs("booking.com", "610.00"), obs("booking.com", "620.00", stay_date="2027-07-15")],
            "direct",
        )
        assert checks(found) == [CHECK_NO_COMMISSION]

    def test_your_own_channel_is_not_asked_for_a_commission(self):
        found = check_value([obs("direct", "610.00")], "direct")
        assert found == []

    @pytest.mark.parametrize("price", [None])
    def test_a_closed_row_is_not_asked_for_a_commission(self, price):
        found = check_value([obs("booking.com", price, available=False)], "direct")
        assert found == []
