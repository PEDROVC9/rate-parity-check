"""What the report says, and what it is careful not to say."""

from __future__ import annotations

import json

from paritycheck.findings import Finding, Report, Severity
from paritycheck.report import render_json, render_text


def report_with(*findings, **kwargs):
    report = Report(source="rates.csv", observation_count=kwargs.pop("count", 10), **kwargs)
    report.extend(list(findings))
    return report


def finding(check="undercut-by-channel", severity=Severity.ERROR, **kwargs):
    return Finding(check=check, severity=severity, message=kwargs.pop("message", "something"), **kwargs)


class TestSeverity:
    def test_ranks(self):
        assert Severity.ERROR.rank > Severity.WARNING.rank > Severity.INFO.rank

    def test_worst_of_nothing_is_nothing(self):
        assert report_with().worst() is None

    def test_worst_picks_the_error(self):
        report = report_with(finding(severity=Severity.INFO), finding(severity=Severity.ERROR))
        assert report.worst() is Severity.ERROR

    def test_counts(self):
        report = report_with(
            finding(severity=Severity.ERROR),
            finding(severity=Severity.WARNING),
            finding(severity=Severity.WARNING),
            finding(severity=Severity.INFO),
        )
        assert (report.errors, report.warnings, report.infos) == (1, 2, 1)


class TestGrouping:
    def test_findings_group_by_check(self):
        report = report_with(finding(check="a"), finding(check="a"), finding(check="b"))
        assert set(report.by_check()) == {"a", "b"}
        assert len(report.by_check()["a"]) == 2

    def test_the_worst_check_comes_first(self):
        report = report_with(
            finding(check="note", severity=Severity.INFO),
            finding(check="breach", severity=Severity.ERROR),
        )
        assert list(report.by_check()) == ["breach", "note"]


class TestLocation:
    def test_a_file_level_finding(self):
        assert finding().location() == "file"

    def test_a_row(self):
        assert finding(row=7).location() == "row 7"

    def test_a_channel_and_a_night(self):
        located = finding(channel="booking.com", stay_date="2027-07-14", room_code="DBL", row=7)
        assert located.location() == "booking.com / 2027-07-14 / DBL (row 7)"

    def test_the_location_stays_inside_ascii(self):
        # This runs on a back-office laptop whose console is as likely to be
        # cp1252 as UTF-8, and a report full of replacement characters reads
        # as a broken tool.
        located = finding(channel="booking.com", stay_date="2027-07-14", room_code="DBL")
        located.location().encode("ascii")


class TestText:
    def test_a_clean_file_says_so(self):
        text = render_text(report_with())
        assert "Nothing to report" in text

    def test_the_source_is_named(self):
        assert "rates.csv" in render_text(report_with())

    def test_the_comparison_counts_are_shown(self):
        report = report_with(comparisons_made=12, comparisons_skipped=3)
        text = render_text(report)
        assert "12 like-for-like" in text and "3 offers not comparable" in text

    def test_a_check_gets_a_headline(self):
        text = render_text(report_with(finding()))
        assert "A channel is selling your room under your own price" in text

    def test_findings_are_capped_per_check(self):
        report = report_with(*[finding(row=n) for n in range(40)])
        text = render_text(report, limit=5)
        assert "and 35 more" in text

    def test_notes_can_be_left_out(self):
        report = report_with(finding(check="not-comparable", severity=Severity.INFO))
        assert "not-comparable" in render_text(report)
        assert "not-comparable" not in render_text(report, show_info=False)

    def test_the_total_gap_is_added_up(self):
        report = report_with(finding(amount="21.00"), finding(amount="5.00"))
        assert "26.00" in render_text(report)

    def test_no_total_line_when_there_is_nothing_to_total(self):
        assert "adds up to" not in render_text(report_with(finding(check="price-cliff")))

    def test_the_whole_report_stays_inside_ascii(self):
        report = report_with(finding(channel="booking.com", stay_date="2027-07-14", amount="21.00"))
        render_text(report).encode("ascii")


class TestJson:
    def test_it_parses(self):
        payload = json.loads(render_json(report_with(finding())))
        assert payload["source"] == "rates.csv"

    def test_the_findings_come_through(self):
        payload = json.loads(render_json(report_with(finding(row=7, channel="booking.com"))))
        assert payload["findings"][0]["row"] == 7
        assert payload["findings"][0]["channel"] == "booking.com"

    def test_the_counts_come_through(self):
        payload = json.loads(render_json(report_with(finding(), finding(severity=Severity.INFO))))
        assert payload["counts"] == {"error": 1, "warning": 0, "info": 1}

    def test_amounts_stay_exact_as_strings(self):
        # A float here would reintroduce the rounding the Decimal parsing
        # exists to avoid, one serialisation later.
        payload = json.loads(render_json(report_with(finding(amount="0.10"), finding(amount="0.20"))))
        assert payload["undercut_total"] == "0.30"

    def test_accented_text_is_not_escaped(self):
        payload = render_json(report_with(finding(message="Habitación")))
        assert "Habitación" in payload
