"""Who is open, and who is paying commission for being closed."""

from __future__ import annotations

from paritycheck.checks.availability import (
    CHECK_ALL_CLOSED,
    CHECK_CHANNEL_CLOSED,
    CHECK_DIRECT_CLOSED,
    check_availability,
)
from paritycheck.findings import Severity
from tests.helpers import checks, obs


def run(observations, direct="direct"):
    return check_availability(observations, direct)


class TestDirectClosed:
    def test_closed_on_your_own_site_while_a_channel_sells_is_an_error(self):
        found = run([obs("direct", None, available=False), obs("booking.com", "320.00", available=True)])
        assert checks(found) == [CHECK_DIRECT_CLOSED]
        assert found[0].severity is Severity.ERROR

    def test_the_message_names_the_channels_selling(self):
        found = run(
            [
                obs("direct", None, available=False),
                obs("booking.com", "320.00", available=True),
                obs("expedia", "320.00", available=True),
            ]
        )
        assert "booking.com" in found[0].message and "expedia" in found[0].message

    def test_a_zero_price_with_no_availability_column_is_still_open(self):
        # Availability is what the availability column says. Price belongs to
        # the price checks, and guessing across the two hides both problems.
        found = run([obs("direct", "0.00"), obs("booking.com", "320.00")])
        assert found == []

    def test_one_open_own_rate_is_enough_to_be_open(self):
        found = run(
            [
                obs("direct", None, available=False),
                obs("direct", "320.00", available=True, meal_plan="RO"),
                obs("booking.com", "320.00", available=True),
            ]
        )
        assert CHECK_DIRECT_CLOSED not in checks(found)


class TestChannelClosed:
    def test_open_direct_and_closed_everywhere_else_is_a_warning(self):
        found = run([obs("direct", "320.00", available=True), obs("booking.com", None, available=False)])
        assert checks(found) == [CHECK_CHANNEL_CLOSED]
        assert found[0].severity is Severity.WARNING

    def test_one_channel_still_open_means_no_warning(self):
        found = run(
            [
                obs("direct", "320.00", available=True),
                obs("booking.com", None, available=False),
                obs("expedia", "320.00", available=True),
            ]
        )
        assert found == []


class TestClosedEverywhere:
    def test_everything_shut_is_worth_a_note(self):
        found = run([obs("direct", None, available=False), obs("booking.com", None, available=False)])
        assert checks(found) == [CHECK_ALL_CLOSED]
        assert found[0].severity is Severity.INFO


class TestScope:
    def test_nothing_is_said_about_a_night_with_no_channel_rows(self):
        assert run([obs("direct", "320.00", available=True)]) == []

    def test_nothing_is_said_about_a_night_with_no_own_rows(self):
        assert run([obs("booking.com", "320.00", available=True)]) == []

    def test_each_room_is_judged_on_its_own(self):
        found = run(
            [
                obs("direct", None, room_code="DBL", available=False),
                obs("booking.com", "320.00", room_code="DBL", available=True),
                obs("direct", "500.00", room_code="SUIT", available=True),
                obs("booking.com", "500.00", room_code="SUIT", available=True),
            ]
        )
        assert [f.room_code for f in found] == ["DBL"]

    def test_each_night_is_judged_on_its_own(self):
        found = run(
            [
                obs("direct", None, stay_date="2027-07-14", available=False),
                obs("booking.com", "320.00", stay_date="2027-07-14", available=True),
                obs("direct", "320.00", stay_date="2027-07-15", available=True),
                obs("booking.com", "320.00", stay_date="2027-07-15", available=True),
            ]
        )
        assert [f.stay_date for f in found] == ["2027-07-14"]

    def test_a_file_with_no_availability_column_says_nothing(self):
        assert run([obs("direct", "320.00"), obs("booking.com", "320.00")]) == []
