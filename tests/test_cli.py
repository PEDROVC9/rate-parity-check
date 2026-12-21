"""The command line, and above all its exit codes."""

from __future__ import annotations

import json

import pytest

from paritycheck.cli import EXIT_FINDINGS, EXIT_OK, EXIT_UNREADABLE, main
from tests.helpers import HEADER, write

CLEAN = (
    f"{HEADER}\n"
    "direct,2027-07-14,DBL,2,BB,flexible,1,320.00,EUR,gross,yes,2027-06-01 09:00,0\n"
    "booking.com,2027-07-14,DBL,2,BB,flexible,1,320.00,EUR,gross,yes,2027-06-01 09:00,15\n"
)

BREACH = (
    f"{HEADER}\n"
    "direct,2027-07-14,DBL,2,BB,flexible,1,320.00,EUR,gross,yes,2027-06-01 09:00,0\n"
    "booking.com,2027-07-14,DBL,2,BB,flexible,1,299.00,EUR,gross,yes,2027-06-01 09:00,15\n"
)


class TestExitCodes:
    def test_a_clean_file_is_zero(self, tmp_path, capsys):
        assert main([str(write(tmp_path, "r.csv", CLEAN))]) == EXIT_OK

    def test_a_breach_is_one(self, tmp_path, capsys):
        assert main([str(write(tmp_path, "r.csv", BREACH))]) == EXIT_FINDINGS

    def test_an_unreadable_file_is_two(self, tmp_path, capsys):
        # Separate on purpose, so a nightly job can tell "your prices are
        # fine" from "the export never arrived".
        assert main([str(tmp_path / "nope.csv")]) == EXIT_UNREADABLE

    def test_the_reason_goes_to_stderr(self, tmp_path, capsys):
        main([str(tmp_path / "nope.csv")])
        assert "does not exist" in capsys.readouterr().err

    def test_fail_on_warning(self, tmp_path, capsys):
        # The clean file has no timestamps problem but does warn about the
        # mapping-free room codes; use a file that only warns.
        text = (
            f"{HEADER}\n"
            "direct,2027-07-14,DBL,2,BB,flexible,1,320.00,EUR,gross,yes,2027-06-01 09:00,0\n"
            "booking.com,2027-07-14,DBL,2,BB,flexible,1,320.00,EUR,gross,yes,2027-05-01 09:00,15\n"
        )
        path = str(write(tmp_path, "r.csv", text))
        assert main([path]) == EXIT_OK
        assert main([path, "--fail-on", "warning"]) == EXIT_FINDINGS

    def test_fail_on_any(self, tmp_path, capsys):
        path = str(write(tmp_path, "r.csv", CLEAN))
        assert main([path]) == EXIT_OK
        assert main([path, "--fail-on", "any"]) == EXIT_OK


class TestOutput:
    def test_text_by_default(self, tmp_path, capsys):
        main([str(write(tmp_path, "r.csv", BREACH))])
        assert "Rate parity check" in capsys.readouterr().out

    def test_json_when_asked(self, tmp_path, capsys):
        main([str(write(tmp_path, "r.csv", BREACH)), "--json"])
        payload = json.loads(capsys.readouterr().out)
        assert payload["counts"]["error"] == 1

    def test_quiet_leaves_out_the_notes(self, tmp_path, capsys):
        text = (
            f"{HEADER}\n"
            "direct,2027-07-14,DBL,2,BB,flexible,1,320.00,EUR,gross,yes,2027-06-01 09:00,0\n"
            "booking.com,2027-07-14,DBL,2,RO,flexible,1,299.00,EUR,gross,yes,2027-06-01 09:00,15\n"
        )
        path = str(write(tmp_path, "r.csv", text))
        main([path])
        assert "not-comparable" in capsys.readouterr().out
        main([path, "--quiet"])
        assert "not-comparable" not in capsys.readouterr().out


class TestOptions:
    def test_a_different_direct_channel(self, tmp_path, capsys):
        text = CLEAN.replace("direct,", "hotel website,", 1)
        path = str(write(tmp_path, "r.csv", text))
        assert main([path]) == EXIT_FINDINGS  # no channel called "direct"
        assert main([path, "--direct-channel", "hotel website"]) == EXIT_OK

    def test_the_tolerance_can_be_widened(self, tmp_path, capsys):
        path = str(write(tmp_path, "r.csv", BREACH))
        assert main([path]) == EXIT_FINDINGS
        assert main([path, "--tolerance", "50"]) == EXIT_OK

    def test_a_bad_number_is_refused_by_the_parser(self, tmp_path):
        with pytest.raises(SystemExit):
            main([str(write(tmp_path, "r.csv", CLEAN)), "--tolerance", "lots"])

    def test_the_date_order_is_passed_through(self, tmp_path, capsys):
        text = (
            f"{HEADER}\n"
            "direct,03/04/2027,DBL,2,BB,flexible,1,320.00,EUR,gross,yes,2027-06-01 09:00,0\n"
            "booking.com,03/04/2027,DBL,2,BB,flexible,1,320.00,EUR,gross,yes,2027-06-01 09:00,15\n"
        )
        path = str(write(tmp_path, "r.csv", text))
        assert main([path]) == EXIT_FINDINGS  # ambiguous dates are an error
        assert main([path, "--date-order", "DMY"]) == EXIT_OK

    def test_a_mapping_file_is_used(self, tmp_path, capsys):
        rates = (
            "channel,stay_date,room_label,price\n"
            "direct,2027-07-14,Double Sea View,320.00\n"
            "booking.com,2027-07-14,Double Room with Sea View,299.00\n"
        )
        mapping = (
            "channel,room_label,room_code\n"
            ",Double Sea View,DBLSV\n"
            "booking.com,Double Room with Sea View,DBLSV\n"
        )
        rates_path = str(write(tmp_path, "r.csv", rates))
        mapping_path = str(write(tmp_path, "m.csv", mapping))
        # Without the mapping the two room names are two different rooms, so
        # there is no comparison to make and no breach to find.
        main([rates_path])
        assert "undercut-by-channel" not in capsys.readouterr().out
        main([rates_path, "--mapping", mapping_path])
        assert "undercut-by-channel" in capsys.readouterr().out

    def test_help_mentions_the_exit_codes(self, tmp_path, capsys):
        with pytest.raises(SystemExit):
            main(["--help"])
        assert "Exit codes" in capsys.readouterr().out
