"""The value parsers, which decide what the file is allowed to mean."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

import pytest

from paritycheck.model import (
    differences,
    parse_bool,
    parse_date,
    parse_datetime,
    parse_int,
    parse_price,
)
from tests.helpers import obs


class TestParsePrice:
    @pytest.mark.parametrize(
        "raw,expected",
        [
            ("100", "100"),
            ("100.50", "100.50"),
            ("0", "0"),
            ("-50", "-50"),
            ("  240.00  ", "240.00"),
        ],
    )
    def test_plain_numbers(self, raw, expected):
        assert parse_price(raw) == Decimal(expected)

    @pytest.mark.parametrize(
        "raw,expected",
        [
            ("1.234,56", "1234.56"),   # Spanish spreadsheet
            ("1,234.56", "1234.56"),   # English spreadsheet
            ("1.234.567,89", "1234567.89"),
            ("1,234,567.89", "1234567.89"),
        ],
    )
    def test_both_separators_the_last_one_is_the_decimal(self, raw, expected):
        assert parse_price(raw) == Decimal(expected)

    @pytest.mark.parametrize("raw,expected", [("1.234", "1234"), ("1,234", "1234")])
    def test_one_separator_before_three_digits_is_thousands(self, raw, expected):
        # 1.234 euros is one thousand two hundred and thirty-four, not one
        # euro twenty-three. Reading it the other way turns a suite into a
        # parity breach of a thousand euros.
        assert parse_price(raw) == Decimal(expected)

    @pytest.mark.parametrize("raw,expected", [("1.23", "1.23"), ("12,5", "12.5")])
    def test_one_separator_before_other_lengths_is_decimal(self, raw, expected):
        assert parse_price(raw) == Decimal(expected)

    @pytest.mark.parametrize(
        "raw,expected",
        [
            ("EUR 320.00", "320.00"),
            ("320,00 €", "320.00"),
            ("$1,299.99", "1299.99"),
        ],
    )
    def test_currency_decoration_is_stripped(self, raw, expected):
        assert parse_price(raw) == Decimal(expected)

    @pytest.mark.parametrize("raw", ["", "   ", "n/a", "-", ".", ",", "sold out"])
    def test_unreadable_is_none_not_zero(self, raw):
        # Zero is a price. Nothing is not, and the difference decides whether
        # a night looks like the cheapest in the hotel.
        assert parse_price(raw) is None

    def test_result_is_decimal_not_float(self):
        total = parse_price("0.10") + parse_price("0.20")
        assert total == Decimal("0.30")


class TestParseDate:
    @pytest.mark.parametrize(
        "raw,expected",
        [
            ("2027-07-14", date(2027, 7, 14)),
            ("2027/07/14", date(2027, 7, 14)),
            ("20270714", date(2027, 7, 14)),
        ],
    )
    def test_iso_forms(self, raw, expected):
        parsed, ambiguous = parse_date(raw)
        assert parsed == expected
        assert ambiguous is False

    def test_unambiguous_day_first(self):
        parsed, ambiguous = parse_date("25/12/2027")
        assert parsed == date(2027, 12, 25)
        assert ambiguous is False

    def test_ambiguous_without_an_order(self):
        parsed, ambiguous = parse_date("03/04/2027")
        assert ambiguous is True
        assert parsed is not None

    @pytest.mark.parametrize(
        "order,expected",
        [("DMY", date(2027, 4, 3)), ("MDY", date(2027, 3, 4))],
    )
    def test_an_order_settles_it(self, order, expected):
        parsed, ambiguous = parse_date("03/04/2027", order)
        assert parsed == expected
        assert ambiguous is False

    def test_same_number_twice_is_not_ambiguous(self):
        _, ambiguous = parse_date("04/04/2027")
        assert ambiguous is False

    @pytest.mark.parametrize("raw", ["", "   ", "soon", "2027-13-45", "nope"])
    def test_unreadable(self, raw):
        parsed, _ = parse_date(raw)
        assert parsed is None


class TestParseDatetime:
    @pytest.mark.parametrize(
        "raw",
        ["2027-06-01 09:00", "2027-06-01T09:00", "2027-06-01 09:00:00", "2027-06-01T09:00:00Z"],
    )
    def test_common_stamps(self, raw):
        assert parse_datetime(raw) == datetime(2027, 6, 1, 9, 0)

    def test_date_only(self):
        assert parse_datetime("2027-06-01") == datetime(2027, 6, 1, 0, 0)

    @pytest.mark.parametrize("raw", ["", "yesterday", "oops"])
    def test_unreadable(self, raw):
        assert parse_datetime(raw) is None


class TestParseBool:
    @pytest.mark.parametrize("raw", ["yes", "Y", "true", "1", "open", "available", "sí"])
    def test_open(self, raw):
        assert parse_bool(raw) is True

    @pytest.mark.parametrize("raw", ["no", "N", "false", "0", "closed", "sold out"])
    def test_closed(self, raw):
        assert parse_bool(raw) is False

    @pytest.mark.parametrize("raw,expected", [("3", True), ("0", False), ("12", True)])
    def test_a_room_count_is_availability(self, raw, expected):
        assert parse_bool(raw) is expected

    @pytest.mark.parametrize("raw", ["", "   ", "maybe"])
    def test_unknown_is_none(self, raw):
        assert parse_bool(raw) is None


class TestParseInt:
    @pytest.mark.parametrize("raw,expected", [("2", 2), (" 3 ", 3), ("2 adults", 2)])
    def test_reads_a_number(self, raw, expected):
        assert parse_int(raw) == expected

    @pytest.mark.parametrize("raw", ["", "  ", "two", "-"])
    def test_unreadable(self, raw):
        assert parse_int(raw) is None


class TestProductIdentity:
    def test_identical_offers_share_a_product(self):
        assert obs("direct").product == obs("booking.com").product

    @pytest.mark.parametrize(
        "field,value",
        [
            ("stay_date", "2027-07-15"),
            ("room_code", "SUIT"),
            ("occupancy", 3),
            ("meal_plan", "RO"),
            ("cancellation", "non_refundable"),
            ("min_nights", 2),
            ("currency", "GBP"),
            ("tax_basis", "net"),
        ],
    )
    def test_every_attribute_changes_the_product(self, field, value):
        assert obs().product != obs(**{field: value}).product

    def test_channel_and_price_do_not_change_the_product(self):
        # The whole point: the same room on two channels at two prices is one
        # product, which is why the prices can be compared at all.
        a = obs("direct", "320.00")
        b = obs("booking.com", "299.00")
        assert a.product == b.product

    def test_differences_names_what_stopped_the_comparison(self):
        reasons = differences(obs(), obs(meal_plan="RO"))
        assert len(reasons) == 1
        assert "board basis" in reasons[0]
        assert "RO" in reasons[0] and "BB" in reasons[0]

    def test_differences_is_empty_for_the_same_product(self):
        assert differences(obs("direct"), obs("expedia")) == []

    def test_differences_lists_all_of_them(self):
        reasons = differences(obs(), obs(meal_plan="RO", tax_basis="net", occupancy=1))
        assert len(reasons) == 3

    def test_night_ignores_everything_but_date_and_room(self):
        assert obs(meal_plan="RO").night == obs(meal_plan="HB").night
