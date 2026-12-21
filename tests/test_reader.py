"""Turning rows into observations, and refusing to invent the rest."""

from __future__ import annotations

import pytest

from paritycheck.errors import MissingColumnError
from paritycheck.loader import load
from paritycheck.mapping import load_mapping
from paritycheck.reader import (
    CHECK_AMBIGUOUS_DATE,
    CHECK_MISSING_DIMENSION,
    CHECK_UNKNOWN_TERM,
    CHECK_UNMAPPED_ROOM,
    CHECK_UNREADABLE,
    build,
)
from paritycheck.findings import Severity
from tests.helpers import HEADER, checks, write


def read(tmp_path, body, header=HEADER, **kwargs):
    return build(load(write(tmp_path, "r.csv", f"{header}\n{body}")), **kwargs)


FULL = "direct,2027-07-14,DBL,2,BB,flexible,1,320.00,EUR,gross,yes,2027-06-01 09:00,0"


class TestHappyPath:
    def test_a_complete_row(self, tmp_path):
        parsed = read(tmp_path, FULL)
        assert len(parsed.observations) == 1
        observation = parsed.observations[0]
        assert observation.channel == "direct"
        assert str(observation.price) == "320.00"
        assert observation.available is True

    def test_the_row_number_is_the_one_in_the_spreadsheet(self, tmp_path):
        # The header is row 1, so the first record is row 2. A zero-based
        # index here makes the report slower to act on.
        assert read(tmp_path, FULL).observations[0].row == 2


class TestRequiredColumns:
    @pytest.mark.parametrize("missing", ["channel", "stay_date"])
    def test_a_file_without_one_says_so(self, tmp_path, missing):
        header = ",".join(c for c in HEADER.split(",") if c != missing)
        body = ",".join("x" for _ in header.split(","))
        with pytest.raises(MissingColumnError, match=missing.replace("_", " ")):
            read(tmp_path, body, header=header)


class TestSkippedRows:
    def test_a_row_with_no_channel(self, tmp_path):
        parsed = read(tmp_path, ",2027-07-14,DBL,2,BB,flexible,1,320.00,EUR,gross,yes,,0")
        assert parsed.observations == []
        assert checks(parsed.findings) == [CHECK_UNREADABLE]

    def test_a_row_with_an_unreadable_date(self, tmp_path):
        parsed = read(tmp_path, "direct,soon,DBL,2,BB,flexible,1,320.00,EUR,gross,yes,,0")
        assert parsed.observations == []
        assert CHECK_UNREADABLE in checks(parsed.findings)

    def test_a_row_with_no_price_and_no_closure(self, tmp_path):
        parsed = read(tmp_path, "direct,2027-07-14,DBL,2,BB,flexible,1,,EUR,gross,yes,,0")
        assert parsed.observations == []
        assert CHECK_UNREADABLE in checks(parsed.findings)

    def test_a_row_with_no_price_that_says_it_is_closed_is_kept(self, tmp_path):
        parsed = read(tmp_path, "direct,2027-07-14,DBL,2,BB,flexible,1,,EUR,gross,no,,0")
        assert len(parsed.observations) == 1
        assert parsed.observations[0].price is None
        assert parsed.observations[0].available is False

    def test_a_skipped_row_does_not_stop_the_others(self, tmp_path):
        body = ",2027-07-14,DBL,2,BB,flexible,1,320,EUR,gross,yes,,0\n" + FULL
        parsed = read(tmp_path, body)
        assert len(parsed.observations) == 1


class TestAmbiguousDates:
    def test_a_date_that_could_be_two_days_is_an_error(self, tmp_path):
        parsed = read(tmp_path, "direct,03/04/2027,DBL,2,BB,flexible,1,320,EUR,gross,yes,,0")
        assert CHECK_AMBIGUOUS_DATE in checks(parsed.findings)
        finding = [f for f in parsed.findings if f.check == CHECK_AMBIGUOUS_DATE][0]
        assert finding.severity is Severity.ERROR

    def test_an_order_settles_it(self, tmp_path):
        parsed = read(
            tmp_path,
            "direct,03/04/2027,DBL,2,BB,flexible,1,320,EUR,gross,yes,,0",
            date_order="DMY",
        )
        assert CHECK_AMBIGUOUS_DATE not in checks(parsed.findings)
        assert parsed.observations[0].stay_date.month == 4


class TestTerms:
    @pytest.mark.parametrize(
        "written,expected",
        [
            ("BB", "BB"), ("bed and breakfast", "BB"), ("Desayuno", "BB"),
            ("HB", "HB"), ("media pension", "HB"),
            ("RO", "RO"), ("Room Only", "RO"), ("solo alojamiento", "RO"),
            ("AI", "AI"), ("todo incluido", "AI"),
        ],
    )
    def test_board_basis_in_three_languages(self, tmp_path, written, expected):
        body = f"direct,2027-07-14,DBL,2,{written},flexible,1,320,EUR,gross,yes,,0"
        assert read(tmp_path, body).observations[0].meal_plan == expected

    @pytest.mark.parametrize(
        "written,expected",
        [
            ("flexible", "flexible"), ("free cancellation", "flexible"),
            ("NR", "non_refundable"), ("non refundable", "non_refundable"),
            ("no reembolsable", "non_refundable"), ("partial", "partial"),
        ],
    )
    def test_cancellation_terms(self, tmp_path, written, expected):
        body = f"direct,2027-07-14,DBL,2,BB,{written},1,320,EUR,gross,yes,,0"
        assert read(tmp_path, body).observations[0].cancellation == expected

    @pytest.mark.parametrize(
        "written,expected",
        [
            ("gross", "gross"), ("tax included", "gross"), ("IVA incluido", "gross"),
            ("net", "net"), ("excl", "net"), ("sin impuestos", "net"),
        ],
    )
    def test_tax_basis(self, tmp_path, written, expected):
        body = f"direct,2027-07-14,DBL,2,BB,flexible,1,320,EUR,{written},yes,,0"
        assert read(tmp_path, body).observations[0].tax_basis == expected

    def test_an_unrecognised_term_becomes_its_own_class(self, tmp_path):
        # Not a guess at the nearest known one. It then matches nothing, and
        # the report says the two offers were not comparable, which is true.
        body = "direct,2027-07-14,DBL,2,Bed & Brunch,flexible,1,320,EUR,gross,yes,,0"
        parsed = read(tmp_path, body)
        assert parsed.observations[0].meal_plan == "BED & BRUNCH"
        assert CHECK_UNKNOWN_TERM in checks(parsed.findings)


class TestMissingDimensions:
    def test_an_absent_column_is_warned_about_once(self, tmp_path):
        header = "channel,stay_date,room_code,price"
        parsed = read(tmp_path, "direct,2027-07-14,DBL,320", header=header)
        dimension_findings = [f for f in parsed.findings if f.check == CHECK_MISSING_DIMENSION]
        assert {"occupancy", "meal_plan", "cancellation", "tax_basis", "currency"} == set(
            parsed.absent_dimensions
        )
        assert len(dimension_findings) == 5

    def test_rows_still_compare_when_a_column_is_absent(self, tmp_path):
        header = "channel,stay_date,room_code,price"
        body = "direct,2027-07-14,DBL,320\nbooking.com,2027-07-14,DBL,299"
        parsed = read(tmp_path, body, header=header)
        a, b = parsed.observations
        assert a.product == b.product

    def test_the_warning_says_what_it_costs_you(self, tmp_path):
        header = "channel,stay_date,room_code,price"
        parsed = read(tmp_path, "direct,2027-07-14,DBL,320", header=header)
        messages = " ".join(f.message for f in parsed.findings)
        assert "only look identical" not in messages
        assert "may not be" in messages or "rather than one product" in messages


class TestRoomMapping:
    def test_a_label_is_resolved_to_a_code(self, tmp_path):
        mapping = load_mapping(
            write(tmp_path, "m.csv", "channel,room_label,room_code\n,Sea View Double,DBLSV")
        )
        header = "channel,stay_date,room_label,price"
        parsed = read(
            tmp_path, "booking.com,2027-07-14,Sea View Double,320", header=header, mapping=mapping
        )
        assert parsed.observations[0].room_code == "DBLSV"

    def test_an_unmapped_label_is_reported_and_used_as_it_is(self, tmp_path):
        mapping = load_mapping(
            write(tmp_path, "m.csv", "channel,room_label,room_code\n,Suite,SUIT")
        )
        header = "channel,stay_date,room_label,price"
        parsed = read(
            tmp_path, "booking.com,2027-07-14,Penthouse,320", header=header, mapping=mapping
        )
        assert parsed.observations[0].room_code == "Penthouse"
        assert CHECK_UNMAPPED_ROOM in checks(parsed.findings)

    def test_an_explicit_code_is_not_overwritten(self, tmp_path):
        mapping = load_mapping(
            write(tmp_path, "m.csv", "channel,room_label,room_code\n,Sea View Double,DBLSV")
        )
        body = "booking.com,2027-07-14,DBL,2,BB,flexible,1,320,EUR,gross,yes,,0"
        parsed = read(tmp_path, body, mapping=mapping)
        assert parsed.observations[0].room_code == "DBL"
