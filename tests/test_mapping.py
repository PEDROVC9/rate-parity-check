"""Matching a channel's room names to the hotel's room codes."""

from __future__ import annotations

import pytest

from paritycheck.errors import MissingColumnError
from paritycheck.mapping import load_mapping, normalise_label
from tests.helpers import write


class TestNormaliseLabel:
    @pytest.mark.parametrize(
        "raw",
        [
            "Double Room, Sea View",
            "double room - sea view",
            "  Double  Room / Sea View ",
            "Double Room (Sea View)",
        ],
    )
    def test_punctuation_and_case_do_not_matter(self, raw):
        assert normalise_label(raw) == "double room sea view"


class TestLoadMapping:
    def test_a_channel_specific_entry(self, tmp_path):
        mapping = load_mapping(
            write(tmp_path, "m.csv", "channel,room_label,room_code\nbooking.com,Sea View Double,DBLSV")
        )
        assert mapping.resolve("booking.com", "Sea View Double") == "DBLSV"

    def test_a_channel_specific_entry_does_not_leak_to_another_channel(self, tmp_path):
        # The same words mean different rooms on different channels, which is
        # how a sea view ends up compared against an interior.
        mapping = load_mapping(
            write(tmp_path, "m.csv", "channel,room_label,room_code\nbooking.com,Superior,SUP")
        )
        assert mapping.resolve("expedia", "Superior") is None

    def test_a_row_with_no_channel_applies_everywhere(self, tmp_path):
        mapping = load_mapping(
            write(tmp_path, "m.csv", "channel,room_label,room_code\n,Sea View Double,DBLSV")
        )
        assert mapping.resolve("expedia", "Sea View Double") == "DBLSV"
        assert mapping.resolve("hotelbeds", "Sea View Double") == "DBLSV"

    def test_a_channel_entry_wins_over_the_general_one(self, tmp_path):
        text = (
            "channel,room_label,room_code\n"
            ",Superior,SUP\n"
            "booking.com,Superior,SUPSV"
        )
        mapping = load_mapping(write(tmp_path, "m.csv", text))
        assert mapping.resolve("booking.com", "Superior") == "SUPSV"
        assert mapping.resolve("expedia", "Superior") == "SUP"

    def test_matching_ignores_case_and_punctuation(self, tmp_path):
        mapping = load_mapping(
            write(tmp_path, "m.csv", "channel,room_label,room_code\n,Double Room - Sea View,DBLSV")
        )
        assert mapping.resolve("any", "double room, sea view") == "DBLSV"

    def test_an_unknown_label(self, tmp_path):
        mapping = load_mapping(
            write(tmp_path, "m.csv", "channel,room_label,room_code\n,Suite,SUIT")
        )
        assert mapping.resolve("any", "Penthouse") is None

    def test_a_blank_label(self, tmp_path):
        mapping = load_mapping(
            write(tmp_path, "m.csv", "channel,room_label,room_code\n,Suite,SUIT")
        )
        assert mapping.resolve("any", "   ") is None

    def test_incomplete_rows_are_ignored(self, tmp_path):
        text = "channel,room_label,room_code\n,Suite,\n,,DBL\n,Double,DBL"
        mapping = load_mapping(write(tmp_path, "m.csv", text))
        assert mapping.known_codes == {"DBL"}

    def test_a_file_without_the_columns_says_what_it_needs(self, tmp_path):
        with pytest.raises(MissingColumnError, match="room label"):
            load_mapping(write(tmp_path, "m.csv", "channel,price\nbooking.com,320"))

    def test_an_empty_mapping_is_falsy(self, tmp_path):
        mapping = load_mapping(write(tmp_path, "m.csv", "channel,room_label,room_code\n,Suite,"))
        assert not mapping
