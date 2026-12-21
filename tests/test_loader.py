"""Opening files that were produced by somebody else's software."""

from __future__ import annotations

import pytest

from paritycheck.errors import EmptyFileError, FileFormatError
from paritycheck.loader import load, normalise_header
from tests.helpers import write


class TestNormaliseHeader:
    @pytest.mark.parametrize(
        "raw", ["Stay Date", "stay_date", "STAY-DATE", " stay date ", "Stay.Date", "StayDate*"]
    )
    def test_spellings_collapse(self, raw):
        assert normalise_header(raw) == "staydate"


class TestDelimiters:
    @pytest.mark.parametrize("delimiter", [",", ";", "\t", "|"])
    def test_each_delimiter(self, tmp_path, delimiter):
        header = delimiter.join(["channel", "stay_date", "price"])
        row = delimiter.join(["direct", "2027-07-14", "320.00"])
        table = load(write(tmp_path, "r.csv", f"{header}\n{row}"))
        assert table.delimiter == delimiter
        assert table.rows[0]["price"] == "320.00"

    def test_commas_inside_a_room_name_do_not_win(self, tmp_path):
        # Sniffing on the body would pick the comma here. Sniffing on the
        # header gets it right, which is why the header is what is used.
        text = (
            "channel;stay_date;room_label;price\n"
            "direct;2027-07-14;Double, sea view, balcony;320.00"
        )
        table = load(write(tmp_path, "r.csv", text))
        assert table.delimiter == ";"
        assert table.rows[0]["room_label"] == "Double, sea view, balcony"


class TestEncodings:
    @pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig", "cp1252"])
    def test_accented_room_names_survive(self, tmp_path, encoding):
        path = tmp_path / "r.csv"
        path.write_bytes(
            "channel,stay_date,room_label,price\ndirect,2027-07-14,Habitación,320\n".encode(
                encoding
            )
        )
        table = load(path)
        assert table.rows[0]["room_label"] == "Habitación"

    def test_a_byte_order_mark_does_not_become_part_of_the_first_header(self, tmp_path):
        path = tmp_path / "r.csv"
        path.write_bytes("channel,stay_date,price\ndirect,2027-07-14,320\n".encode("utf-8-sig"))
        assert load(path).has("channel")


class TestHeaderAliases:
    @pytest.mark.parametrize("alias", ["channel", "source", "OTA", "Site", "canal"])
    def test_channel_aliases(self, tmp_path, alias):
        table = load(write(tmp_path, "r.csv", f"{alias},stay_date,price\ndirect,2027-07-14,320"))
        assert table.has("channel")

    @pytest.mark.parametrize("alias", ["price", "rate", "Amount", "precio", "tarifa"])
    def test_price_aliases(self, tmp_path, alias):
        table = load(write(tmp_path, "r.csv", f"channel,stay_date,{alias}\ndirect,2027-07-14,320"))
        assert table.has("price")

    @pytest.mark.parametrize("alias", ["meal_plan", "board", "Board Basis", "regimen"])
    def test_board_aliases(self, tmp_path, alias):
        table = load(write(tmp_path, "r.csv", f"channel,stay_date,{alias}\ndirect,2027-07-14,BB"))
        assert table.has("meal_plan")

    def test_an_unknown_column_is_reported_not_silently_dropped(self, tmp_path):
        table = load(
            write(tmp_path, "r.csv", "channel,stay_date,wobble\ndirect,2027-07-14,x")
        )
        assert table.unmapped_columns == ["wobble"]
        assert "wobble" not in table.columns

    def test_an_unknown_column_does_not_shift_the_ones_after_it(self, tmp_path):
        table = load(
            write(tmp_path, "r.csv", "channel,wobble,price\ndirect,x,320")
        )
        assert table.rows[0]["price"] == "320"


class TestRows:
    def test_values_are_stripped(self, tmp_path):
        table = load(write(tmp_path, "r.csv", "channel,stay_date,price\n  direct , 2027-07-14 , 320 "))
        assert table.rows[0]["channel"] == "direct"

    def test_blank_lines_are_skipped(self, tmp_path):
        text = "channel,stay_date,price\ndirect,2027-07-14,320\n,,\ndirect,2027-07-15,340"
        assert len(load(write(tmp_path, "r.csv", text)).rows) == 2

    def test_a_short_row_still_loads(self, tmp_path):
        table = load(write(tmp_path, "r.csv", "channel,stay_date,price\ndirect,2027-07-14"))
        assert table.rows[0]["price"] == ""


class TestRefusals:
    def test_a_missing_file(self, tmp_path):
        with pytest.raises(FileFormatError, match="does not exist"):
            load(tmp_path / "nope.csv")

    def test_an_empty_file(self, tmp_path):
        path = tmp_path / "r.csv"
        path.write_text("", encoding="utf-8")
        with pytest.raises(EmptyFileError):
            load(path)

    def test_a_header_with_no_rows(self, tmp_path):
        path = tmp_path / "r.csv"
        path.write_text("channel,stay_date,price\n", encoding="utf-8")
        with pytest.raises(EmptyFileError, match="no rate observations"):
            load(path)

    def test_an_excel_workbook_says_what_to_do(self, tmp_path):
        path = tmp_path / "r.xlsx"
        path.write_bytes(b"PK\x03\x04 not really a workbook")
        with pytest.raises(FileFormatError, match="Save it as CSV"):
            load(path)
